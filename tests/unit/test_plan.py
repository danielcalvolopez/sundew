from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from qa.agent.plan import Plan, PlanError, PlanStep, format_plan, make_plan
from qa.models import AgentVersion, RunRequest
from tests.fakes import FakeAnthropic

V2 = AgentVersion(name="v2-test", strategy="B", model="claude-haiku-5-5", effort="medium",
                  prompt_file="src/qa/prompts/agent_v2.md")
REQ = RunRequest(target_url="http://127.0.0.1:1/", flows=["Sign up", "Write an article"], agent_version="v2-test",
                 authorised=True)
PLAN = Plan(steps=[PlanStep(flow=1, action_intent="open sign-up", expected_result="a sign-up form"),
                   PlanStep(flow=2, action_intent="publish", expected_result="the article page")])


def test_make_plan_request_shape():
    client = FakeAnthropic(parsed=[PLAN])
    plan, usage = make_plan(client, V2, REQ, "SYSTEM")
    assert plan == PLAN and usage.input_tokens == 500
    call = client.calls[0]
    assert call["output_format"] is Plan
    assert call["model"] == "claude-haiku-5-5" and call["system"] == "SYSTEM"
    assert call["output_config"] == {"effort": "medium"}
    assert call["max_tokens"] > 0
    assert not {"temperature", "fallbacks", "thinking", "tools"} & set(call)
    content = call["messages"][0]["content"]
    assert "1. Sign up" in content and "2. Write an article" in content
    assert "page_snapshot" not in content


def test_unparsed_plan_raises():
    with pytest.raises(PlanError, match="plan"):
        make_plan(FakeAnthropic(parsed=[None]), V2, REQ, "S")


def test_empty_plan_raises():
    with pytest.raises(PlanError, match="no steps"):
        make_plan(FakeAnthropic(parsed=[Plan(steps=[])]), V2, REQ, "S")


def test_parse_validation_error_raises_plan_error():
    with pytest.raises(PlanError, match="did not parse"):
        make_plan(FakeAnthropic(parsed=[invalid_json()]), V2, REQ, "S")


def invalid_json() -> ValidationError:
    try:
        Plan.model_validate_json("I can't help with that.")
    except ValidationError as e:
        return e


@pytest.mark.parametrize("flow", [0, 3])
def test_step_flow_out_of_range_raises(flow):
    bad = Plan(steps=[PlanStep(flow=flow, action_intent="a", expected_result="b")])
    with pytest.raises(PlanError, match="flow"):
        make_plan(FakeAnthropic(parsed=[bad]), V2, REQ, "S")


def test_refusal_raises_with_refusal_flag_and_usage():
    refused = SimpleNamespace(parsed_output=None, stop_reason="refusal",
                              usage=SimpleNamespace(input_tokens=10, output_tokens=1))
    with pytest.raises(PlanError) as e:
        make_plan(FakeAnthropic(parsed=[refused]), V2, REQ, "S")
    assert e.value.refusal is True and e.value.usage.input_tokens == 10


def test_format_plan_numbers_steps_from_one():
    text = format_plan(PLAN)
    assert "1. (flow 1) open sign-up" in text and "Expected: a sign-up form" in text
    assert "2. (flow 2) publish" in text
