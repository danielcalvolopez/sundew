from datetime import UTC, datetime, timedelta

import boto3
import pytest
from botocore.exceptions import ClientError, WaiterError
from botocore.stub import Stubber

from qa.models import AppVariant
from qa.worker import ecs_sandbox
from qa.worker.sandbox import Sandbox

RUN_ID = "11111111-1111-1111-1111-111111111111"
ARN = "arn:aws:ecs:eu-west-2:1:task/sundew/abc"


@pytest.fixture
def ecs(monkeypatch):
    monkeypatch.setenv("QA_SANDBOX_SUBNETS", "subnet-a,subnet-b")
    monkeypatch.setenv("QA_SANDBOX_SG", "sg-1")
    monkeypatch.setenv("QA_ECS_CLUSTER", "sundew")
    client = boto3.client("ecs", region_name="eu-west-2", aws_access_key_id="x", aws_secret_access_key="x")
    waited = []
    monkeypatch.setattr(ecs_sandbox, "_ecs", lambda: client)
    monkeypatch.setattr(ecs_sandbox, "_wait_port", lambda host, port, timeout_s: waited.append((host, port)))
    with Stubber(client) as stub:
        stub.waited = waited
        yield stub


def run_task_params(family, overrides=None):
    params = {"cluster": "sundew", "taskDefinition": family, "launchType": "FARGATE", "startedBy": f"sundew:{RUN_ID}",
              "networkConfiguration": {"awsvpcConfiguration": {
                  "subnets": ["subnet-a", "subnet-b"], "securityGroups": ["sg-1"], "assignPublicIp": "DISABLED"}}}
    if overrides:
        params["overrides"] = {"containerOverrides": overrides}
    return params


def described(ip=None, status="RUNNING", started_by=f"sundew:{RUN_ID}", created=None):
    task = {"taskArn": ARN, "lastStatus": status, "startedBy": started_by,
            "createdAt": created or datetime.now(UTC),
            "attachments": [{"type": "ElasticNetworkInterface",
                             "details": [{"name": "subnetId", "value": "subnet-a"},
                                         {"name": "privateIPv4Address", "value": ip}]}] if ip else []}
    return {"tasks": [task], "failures": []}


def expect_start(stub, family, overrides=None, ip="10.0.2.7"):
    stub.add_response("run_task", {"tasks": [{"taskArn": ARN}], "failures": []}, run_task_params(family, overrides))
    stub.add_response("describe_tasks", described(ip), {"cluster": "sundew", "tasks": [ARN]})
    stub.add_response("describe_tasks", described(ip), {"cluster": "sundew", "tasks": [ARN]})


def test_start_runs_the_app_task_with_the_flag_on_the_app_container_only(ecs):
    expect_start(ecs, "sundew-sandbox-shop", [{"name": "app", "environment": [{"name": "QA_BUG", "value": "t03"}]}])
    sb = ecs_sandbox.start_ecs_sandbox(RUN_ID, "localhost", AppVariant(app="shop", flag="t03"))
    assert sb.ws_endpoint == "ws://10.0.2.7:3000/"
    assert (sb.task_arn, sb.target_host) == (ARN, "localhost")
    assert ecs.waited == [("10.0.2.7", 3000)]


def test_start_without_a_variant_runs_the_plain_sandbox_task(ecs):
    expect_start(ecs, "sundew-sandbox")
    assert ecs_sandbox.start_ecs_sandbox(RUN_ID, "example.com", None).ws_endpoint == "ws://10.0.2.7:3000/"


def test_start_with_a_clean_variant_sets_no_override(ecs):
    expect_start(ecs, "sundew-sandbox-shop")
    ecs_sandbox.start_ecs_sandbox(RUN_ID, "localhost", AppVariant(app="shop", flag=None))


def test_start_failure_stops_the_task(ecs):
    ecs.add_response("run_task", {"tasks": [{"taskArn": ARN}], "failures": []}, run_task_params("sundew-sandbox"))
    ecs.add_response("describe_tasks", described(status="STOPPED"), {"cluster": "sundew", "tasks": [ARN]})
    ecs.add_response("stop_task", {}, {"cluster": "sundew", "task": ARN, "reason": "sundew: sandbox failed to start"})
    with pytest.raises(WaiterError):
        ecs_sandbox.start_ecs_sandbox(RUN_ID, "x", None)
    ecs.assert_no_pending_responses()


def test_stop_is_idempotent(ecs):
    ecs.add_client_error("stop_task", "InvalidParameterException", "The referenced task was not found.")
    ecs_sandbox.stop_ecs_sandbox(Sandbox(container="", network="", ws_endpoint="", target_host="", task_arn=ARN))


def test_stop_surfaces_real_errors(ecs):
    ecs.add_client_error("stop_task", "AccessDeniedException", "not authorized")
    with pytest.raises(ClientError):
        ecs_sandbox.stop_ecs_sandbox(Sandbox(container="", network="", ws_endpoint="", target_host="", task_arn=ARN))


def test_stop_surfaces_a_wrong_cluster(ecs):
    ecs.add_client_error("stop_task", "ClusterNotFoundException", "Cluster not found.")
    with pytest.raises(ClientError):
        ecs_sandbox.stop_ecs_sandbox(Sandbox(container="", network="", ws_endpoint="", target_host="", task_arn=ARN))


def test_reap_stops_only_old_sundew_tasks(ecs):
    old, young, other = (ARN + s for s in ("-old", "-young", "-other"))
    now = datetime.now(UTC)
    ecs.add_response("list_tasks", {"taskArns": [old, young, other]}, {"cluster": "sundew", "desiredStatus": "RUNNING"})

    def task(arn, started_by, age):
        return described(started_by=started_by, created=now - timedelta(seconds=age))["tasks"][0] | {"taskArn": arn}

    ecs.add_response("describe_tasks", {"tasks": [task(old, "sundew:a", 5000), task(young, "sundew:b", 10),
                                                   task(other, "ecs-svc/1", 5000)], "failures": []},
                     {"cluster": "sundew", "tasks": [old, young, other]})
    ecs.add_response("stop_task", {}, {"cluster": "sundew", "task": old, "reason": "sundew: reaped stale sandbox"})
    assert ecs_sandbox.reap_ecs_sandboxes(3900) == 1
    ecs.assert_no_pending_responses()
