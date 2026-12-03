"""ECS Fargate sandbox driver: one task per run, in the private subnets, with the benchmark app as a sidecar."""

import os
import sys
from datetime import UTC, datetime
from uuid import UUID

import boto3
from botocore.exceptions import ClientError

from qa.models import AppVariant
from qa.worker.sandbox import PORT, START_TIMEOUT_S, Sandbox, _wait_port

STARTED_BY = "sundew:"
APP_CONTAINER = "app"


def _ecs():
    return boto3.client("ecs")


def _cluster() -> str:
    return os.environ.get("QA_ECS_CLUSTER", "sundew")


def _private_ip(task: dict) -> str:
    for attachment in task["attachments"]:
        for detail in attachment["details"]:
            if detail["name"] == "privateIPv4Address":
                return detail["value"]
    raise RuntimeError(f"task {task['taskArn']} has no private IP")


def start_ecs_sandbox(run_id: UUID, target_host: str, app_variant: AppVariant | None) -> Sandbox:
    ecs, cluster = _ecs(), _cluster()
    params = {
        "cluster": cluster, "launchType": "FARGATE", "startedBy": f"{STARTED_BY}{run_id}",
        "taskDefinition": f"sundew-sandbox-{app_variant.app}" if app_variant else "sundew-sandbox",
        "networkConfiguration": {"awsvpcConfiguration": {
            "subnets": os.environ["QA_SANDBOX_SUBNETS"].split(","),
            "securityGroups": [os.environ["QA_SANDBOX_SG"]], "assignPublicIp": "DISABLED"}},
    }
    if app_variant and app_variant.flag:
        params["overrides"] = {"containerOverrides": [
            {"name": APP_CONTAINER, "environment": [{"name": "QA_BUG", "value": app_variant.flag}]}]}
    resp = ecs.run_task(**params)
    if not resp["tasks"]:
        raise RuntimeError(f"ecs run_task failed: {resp['failures']}")
    arn = resp["tasks"][0]["taskArn"]
    sb = Sandbox(container="", network="", ws_endpoint="", target_host=target_host, task_arn=arn)
    try:
        ecs.get_waiter("tasks_running").wait(
            cluster=cluster, tasks=[arn], WaiterConfig={"Delay": 3, "MaxAttempts": START_TIMEOUT_S * 4 // 3})
        ip = _private_ip(ecs.describe_tasks(cluster=cluster, tasks=[arn])["tasks"][0])
        _wait_port(ip, PORT, START_TIMEOUT_S)
        sb.ws_endpoint = f"ws://{ip}:{PORT}/"
    except Exception:
        stop_ecs_sandbox(sb, "sundew: sandbox failed to start")
        raise
    return sb


def stop_ecs_sandbox(sb: Sandbox, reason: str = "sundew: run finished") -> None:
    try:
        _ecs().stop_task(cluster=_cluster(), task=sb.task_arn, reason=reason)
    except ClientError as e:
        err = e.response["Error"]
        if err["Code"] == "InvalidParameterException" and "not found" in err["Message"].lower():
            return  # already stopped or gone
        print(f"ecs stop_task {sb.task_arn} failed: {e}", file=sys.stderr, flush=True)
        raise


def reap_ecs_sandboxes(max_age_s: int) -> int:
    """Stop sundew tasks older than max_age_s (left behind by a dead worker)."""
    ecs, cluster = _ecs(), _cluster()
    arns = ecs.list_tasks(cluster=cluster, desiredStatus="RUNNING")["taskArns"]  # ponytail: first page only, 100 tasks
    if not arns:
        return 0
    cutoff = datetime.now(UTC).timestamp() - max_age_s
    stale = [t["taskArn"] for t in ecs.describe_tasks(cluster=cluster, tasks=arns)["tasks"]
             if t.get("startedBy", "").startswith(STARTED_BY) and t["createdAt"].timestamp() < cutoff]
    for arn in stale:
        stop_ecs_sandbox(Sandbox(container="", network="", ws_endpoint="", target_host="", task_arn=arn),
                         "sundew: reaped stale sandbox")
    return len(stale)
