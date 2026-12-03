from typing import Any

from pydantic import BaseModel, ValidationError

from qa.models import AgentVersion, RunRequest

MAX_TOKENS = 16_000  # same as the loop's; loop.py imports this module, so it cannot import from there

PLAN_REQUEST = """Before you start testing, write a test plan for these user flows.

Flows:
{flows}

Break each flow into the steps a careful tester takes, in order, and give each step:
- flow: the number of the flow it belongs to.
- action_intent: the action to take, in a few words.
- expected_result: what you should observe once the step has worked, specific enough to check against the page: \
the URL, a heading, a message, or a value you entered that should now be shown.

Include steps that seem routine. A step only passes once its expected result has been seen."""


class PlanStep(BaseModel):
    flow: int  # 1-based index into req.flows
    action_intent: str
    expected_result: str


class Plan(BaseModel):
    steps: list[PlanStep]


class PlanError(Exception):
    def __init__(self, message: str, usage: Any = None, refusal: bool = False):
        super().__init__(message)
        self.usage = usage
        self.refusal = refusal


def make_plan(client, version: AgentVersion, req: RunRequest, system: str) -> tuple[Plan, Any]:
    flows = "\n".join(f"{i}. {flow}" for i, flow in enumerate(req.flows, 1))
    try:
        resp = client.messages.parse(
            model=version.model,
            max_tokens=MAX_TOKENS,
            system=system,
            messages=[{"role": "user", "content": PLAN_REQUEST.format(flows=flows)}],
            output_config={"effort": version.effort},
            output_format=Plan,
        )
    except ValidationError as e:  # the SDK validates the reply text; a reply that isn't a Plan raises here
        raise PlanError(f"plan reply did not parse: {e}") from e
    if resp.stop_reason == "refusal":
        raise PlanError("plan call refused", resp.usage, refusal=True)
    plan = resp.parsed_output
    if plan is None:
        raise PlanError("plan reply did not parse", resp.usage)
    if not plan.steps:
        raise PlanError("plan has no steps", resp.usage)
    if bad := [s.flow for s in plan.steps if not 1 <= s.flow <= len(req.flows)]:
        raise PlanError(f"plan step flow out of range 1..{len(req.flows)}: {bad}", resp.usage)
    return plan, resp.usage


def format_plan(plan: Plan) -> str:
    steps = "\n".join(f"{i}. (flow {s.flow}) {s.action_intent}\n   Expected: {s.expected_result}"
                      for i, s in enumerate(plan.steps, 1))
    return f"Test plan. After each step, call step_passed or step_failed with its number:\n{steps}"
