import json
import time
from collections.abc import Callable
from decimal import Decimal

from pydantic import ValidationError

from qa.agent.browser import BrowserSession
from qa.agent.budget import Budget, LoopDetector
from qa.agent.plan import Plan, PlanError, format_plan, make_plan
from qa.agent.tools import BROWSER_ACTIONS, PLAN_TOOLS, TOOLS, execute_tool, wrap_untrusted
from qa.config import ROOT
from qa.models import AgentVersion, EndReason, Finding, RunRequest, RunResult, StepRecord
from qa.pricing import cost_usd

MAX_TOKENS = 16_000
NUDGE = "Continue testing the flows or call finish."
BETAS = ["context-management-2025-06-27"]
CONTEXT_MANAGEMENT = {"edits": [{"type": "clear_tool_uses_20250919"}]}


def first_message(req: RunRequest, snapshot_text: str) -> str:
    flows = "\n".join(f"{i}. {flow}" for i, flow in enumerate(req.flows, 1))
    return f"Target site: {req.target_url}\n\nFlows to test, in order:\n{flows}\n\nCurrent page:\n" + wrap_untrusted(
        snapshot_text
    )


def _prompt_tokens(usage) -> int:
    return sum(getattr(usage, f, None) or 0 for f in ("input_tokens", "cache_read_input_tokens",
                                                     "cache_creation_input_tokens"))


def _block(block) -> dict:
    return block.model_dump(mode="json", exclude_none=True)


def _text(value: str) -> list[dict]:
    return [{"type": "text", "text": value}]


def _plan_finding(args: dict, plan: Plan, req: RunRequest, url: str) -> Finding:
    k = args["step"]
    step = plan.steps[k - 1]
    return Finding(
        title=args["title"], category=args["category"], severity=args["severity"], flow=req.flows[step.flow - 1],
        expected=step.expected_result, actual=args["observed"], url=url,
        repro_steps=[s.action_intent for s in plan.steps[:k] if s.flow == step.flow], evidence=args["evidence"],
    )


def _shot(session: BrowserSession) -> bytes | None:
    try:
        return session.screenshot()
    except Exception:  # noqa: BLE001 - a step stands without its frame
        return None


def run_agent(
    req: RunRequest,
    version: AgentVersion,
    session: BrowserSession,
    client,
    on_step: Callable[[StepRecord], None] = lambda s: None,
) -> RunResult:
    started = time.monotonic()
    budget, loops = Budget(req.limits), LoopDetector()
    findings: list[Finding] = []
    tokens_in = tokens_out = 0
    end, error, nudged = None, None, False
    plan, tools = None, TOOLS
    system = (ROOT / version.prompt_file).read_text()

    def account(usage) -> Decimal:
        nonlocal tokens_in, tokens_out
        cost = cost_usd(version.model, usage)
        budget.add_step()
        budget.add_cost(cost)
        tokens_in += _prompt_tokens(usage)
        tokens_out += usage.output_tokens or 0
        return cost

    try:
        snapshot = session.open()
        first = first_message(req, snapshot.text)
        if version.strategy == "B":
            t0 = time.monotonic()
            try:
                plan, usage = make_plan(client, version, req, system)
            except PlanError as e:
                if e.usage is not None:
                    account(e.usage)
                if not e.refusal:
                    raise
                end = EndReason.refusal
            else:
                cost = account(usage)
                first += "\n\n" + format_plan(plan)  # outside the untrusted wrapper; not a tool result
                tools = TOOLS + PLAN_TOOLS
                on_step(StepRecord(
                    idx=0, snapshot_hash=snapshot.hash, snapshot_text=snapshot.text,
                    decision={"stop_reason": "plan", "text": []},
                    action={"tools": [{"name": "plan", "input": {}}]},
                    result={"tool_results": [{"is_error": False, "text": [plan.model_dump_json()]}]},
                    tokens_in=_prompt_tokens(usage), tokens_out=usage.output_tokens or 0, cost_usd=cost,
                    duration_ms=int((time.monotonic() - t0) * 1000),
                    started_ms=int((t0 - started) * 1000),  # ponytail: offset from run_agent start, not from context creation; Task 18's video starts a few hundred ms earlier. Store the context's start time if markers visibly drift.
                    screenshot_png=_shot(session),  # frame for the timeline; never added to messages
                ))
        messages: list[dict] = [{"role": "user", "content": first}]
        while end is None:
            if end := budget.exceeded():
                break
            t0 = time.monotonic()
            resp = client.beta.messages.create(
                model=version.model,
                max_tokens=MAX_TOKENS,
                system=system,
                tools=tools,
                tool_choice={"type": "auto"},
                messages=messages,
                output_config={"effort": version.effort},
                betas=BETAS,
                context_management=CONTEXT_MANAGEMENT,
                cache_control={"type": "ephemeral"},
            )
            cost = account(resp.usage)
            if resp.content:  # the API rejects an assistant turn with empty content
                messages.append({"role": "assistant", "content": [_block(b) for b in resp.content]})
            uses = [b for b in resp.content if b.type == "tool_use"]
            results, actions, png = [], [], None

            if resp.stop_reason == "refusal":
                end = EndReason.refusal
            elif not uses:
                if nudged:
                    end = EndReason.finished
                else:
                    nudged = True
                    messages.append({"role": "user", "content": NUDGE})
            for use in uses:
                content, is_error = None, False
                if use.name == "finish":
                    end = EndReason.finished
                    content = [{"type": "text", "text": "ok"}]
                elif plan is not None and use.name in ("step_passed", "step_failed") and not (
                        isinstance(use.input.get("step"), int) and 1 <= use.input["step"] <= len(plan.steps)):
                    content, is_error = _text(f"unknown step {use.input.get('step')}; "
                                              f"the plan has steps 1..{len(plan.steps)}"), True
                elif plan is not None and use.name == "step_passed":
                    content = _text("ok")
                elif use.name == "report_finding" or (plan is not None and use.name == "step_failed"):
                    try:
                        finding = (Finding(**use.input) if use.name == "report_finding"
                                   else _plan_finding(use.input, plan, req, session.page.url))
                    except (ValidationError, TypeError, KeyError) as e:
                        content, is_error = _text(f"invalid finding: {e}"), True
                    else:
                        findings.append(finding)
                        content = _text(json.dumps({"ok": True, "finding_index": len(findings) - 1}))
                        png = _shot(session)
                else:
                    try:
                        content, shot = execute_tool(use.name, use.input, session)
                        png = shot or png
                    except Exception as e:  # noqa: BLE001 - tool failures go back to the model, not up the stack
                        content, is_error = [{"type": "text", "text": f"{type(e).__name__}: {e}"}], True
                    if use.name in BROWSER_ACTIONS:
                        snapshot = session.snapshot()
                        key = f"{use.name}:{json.dumps(use.input, sort_keys=True)}"
                        if loops.record(key, snapshot.hash) and end is None:
                            end = EndReason.loop_detected
                result = {"type": "tool_result", "tool_use_id": use.id, "content": content}
                if is_error:
                    result["is_error"] = True
                results.append(result)
                actions.append({"name": use.name, "input": use.input})
            if results and end is None:
                messages.append({"role": "user", "content": results})

            png = png or _shot(session)  # frame for the timeline; never added to messages
            on_step(StepRecord(
                idx=budget.steps - 1,
                snapshot_hash=snapshot.hash,
                snapshot_text=snapshot.text,
                decision={"stop_reason": resp.stop_reason,
                          "text": [b.text for b in resp.content if b.type == "text"]},
                action={"tools": actions},
                result={"tool_results": [{"is_error": r.get("is_error", False),
                                          "text": [c.get("text", "[image]") for c in r["content"]]} for r in results]},
                tokens_in=_prompt_tokens(resp.usage),
                tokens_out=resp.usage.output_tokens or 0,
                cost_usd=cost,
                duration_ms=int((time.monotonic() - t0) * 1000),
                started_ms=int((t0 - started) * 1000),
                screenshot_png=png,
            ))
    except Exception as e:  # noqa: BLE001 - any failure ends the run as a crash
        end, error = EndReason.crash, repr(e)
    return RunResult(
        findings=findings,
        end_reason=end,
        steps=budget.steps,
        tokens_in=tokens_in,
        tokens_out=tokens_out,
        cost_usd=budget.cost if budget.cost else Decimal(0),
        duration_s=time.monotonic() - started,
        blocked_navigations=session.blocked_navigations,
        error=error,
    )
