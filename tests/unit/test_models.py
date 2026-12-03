from decimal import Decimal

import pytest
from pydantic import ValidationError

from qa.models import AppVariant, Bug, Finding, Limits, Manifest, RunRequest, StepRecord


def req(**kw):
    base = {"target_url": "http://conduit:8080", "flows": ["Log in"], "agent_version": "v1-haiku", "authorised": True}
    return RunRequest(**(base | kw))


REACH = {"app": "a", "repo_url": "r", "commit_sha": "c", "host_url": "http://localhost:1",
         "sandbox_url": "http://a:1", "ready_paths": ["/"]}


def bug(**kw):
    base = {
        "id": "b1", "flag": "b1", "category": "logic", "difficulty": "main_path", "location": "x",
        "trigger": "t", "symptom": "s", "reached_by": "f1", "split": "dev",
    }
    return base | kw


def test_run_request_requires_authorised_true():
    with pytest.raises(ValidationError):
        req(authorised=False)


@pytest.mark.parametrize("url", ["javascript:alert(1)", "ftp://x"])
def test_run_request_rejects_non_http_url(url):
    with pytest.raises(ValidationError):
        req(target_url=url)


@pytest.mark.parametrize("app,flag", [("shop:3", None), ("arn:aws:ecs:eu-west-2:1:task-definition/x", None),
                                      ("shop", "A B"), ("shop", "t03;x")])
def test_app_variant_rejects_task_definition_refs_and_odd_flags(app, flag):
    with pytest.raises(ValidationError):
        AppVariant(app=app, flag=flag)


def test_limits_bounds():
    with pytest.raises(ValidationError):
        Limits(max_steps=0)
    with pytest.raises(ValidationError):
        Limits(max_cost_usd=Decimal(25))


def test_manifest_rejects_duplicate_flag():
    with pytest.raises(ValidationError):
        Manifest(**REACH, bugs=[bug(), bug(id="b2")])


def test_manifest_rejects_layout_bug_on_desktop():
    with pytest.raises(ValidationError):
        Manifest(**REACH, bugs=[bug(category="layout")])
    Manifest(**REACH, bugs=[bug(category="layout", viewport="mobile")])


def test_manifest_rejects_mobile_non_layout_bug():
    with pytest.raises(ValidationError):
        Manifest(**REACH, bugs=[bug(viewport="mobile")])


def test_bug_model_defaults():
    assert Bug(**bug()).kind == "planted"


def test_step_record_dump_excludes_png():
    s = StepRecord(
        idx=0, snapshot_hash="h", snapshot_text="t", decision={}, action={}, result={},
        tokens_in=1, tokens_out=1, cost_usd=Decimal(0), duration_ms=1, started_ms=0, screenshot_png=b"png",
    )
    assert "screenshot_png" not in s.model_dump()
    assert s.screenshot_png == b"png"


def test_finding_fields_are_spec_6_4():
    assert set(Finding.model_fields) == {"title", "category", "severity", "flow", "expected", "actual", "url",
                                         "repro_steps", "evidence", "screenshot_key", "confirmed"}
