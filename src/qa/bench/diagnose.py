import json
import re
from typing import Literal, get_args

from pydantic import BaseModel

from qa import db
from qa.bench.check import wrap_field
from qa.bench.judge import ATTEMPTS, JUDGE_EFFORT, JUDGE_MODEL, MAX_TOKENS, JudgeError
from qa.config import ROOT, load_manifest
from qa.models import Bug, Finding

DIAGNOSE_PROMPT = "src/qa/prompts/diagnose_v1.md"
TRACE_CHARS_PER_STEP = 1500
CLOSING_TAG = re.compile(r"</(\s*(?:trace|flows|bug|finding))", re.IGNORECASE)

Cause = Literal["never_reached", "saw_not_flagged", "flagged_wrong", "gave_up", "misread_flow"]
CAUSES = get_args(Cause)


class Diagnosis(BaseModel):
    cause: Cause
    rationale: str


def _escape(text: str) -> str:
    return CLOSING_TAG.sub(r"<\\/\1", text)


def _step_block(s: dict) -> str:
    decision, action, result = s["model_decision"], s["action"], s["result"]
    calls = [f"{t['name']}({json.dumps(t['input'])})" for t in action.get("tools", [])]
    # ponytail: fixed per-step cut; read the full snapshot from storage if diagnoses miss late-page symptoms
    shown = "\n".join(t[:TRACE_CHARS_PER_STEP] for r in result.get("tool_results", []) for t in r["text"])
    return f"[step {s['idx']}]\nmodel: {' '.join(decision.get('text', []))}\ncalls: {'; '.join(calls)}\nresult: {shown}"


def trace_text(steps: list[dict]) -> str:
    body = _escape("\n\n".join(_step_block(s) for s in steps))
    return f'<trace untrusted="true">\n{body}\n</trace>'


def _bug_json(bug: Bug) -> str:
    return json.dumps(bug.model_dump(mode="json", include={"id", "trigger", "location", "category", "symptom",
                                                           "reached_by"}))


def _prompt(flows: dict[str, str], bug: Bug | None, finding: Finding | None, end_reason: str,
            steps: list[dict]) -> str:
    if finding is not None:
        subject = f"<finding>{_escape(finding.model_dump_json(exclude={'screenshot_key'}))}</finding>\n"
        subject += "This finding is a false alarm: explain why the agent reported it.\n"
    else:
        subject = (f"<bug>{_bug_json(bug)}</bug>\nThe agent missed this bug: explain why. "
                   f"The flow that reaches it is {bug.reached_by}.\n")
    listed = "\n".join(f"{fid}: {text}" for fid, text in flows.items())
    return (f"<flows>\n{_escape(listed)}\n</flows>\n{subject}<end_reason>{end_reason}</end_reason>\n"
            f"{trace_text(steps)}")


def diagnose(client, flows: dict[str, str], bug: Bug | None, finding: Finding | None, end_reason: str,
             steps: list[dict]) -> Diagnosis:
    system = (ROOT / DIAGNOSE_PROMPT).read_text()
    for _ in range(ATTEMPTS):
        resp = client.messages.parse(
            model=JUDGE_MODEL,
            max_tokens=MAX_TOKENS,
            system=system,
            messages=[{"role": "user", "content": _prompt(flows, bug, finding, end_reason, steps)}],
            output_config={"effort": JUDGE_EFFORT},
            output_format=Diagnosis,
        )
        if resp.parsed_output is not None:
            return resp.parsed_output
    raise JudgeError(f"diagnosis did not parse after {ATTEMPTS} attempts")


def confirm_session(conn, bench_id: int, ask=input, show=print) -> None:
    pending = db.unconfirmed_labels(conn, bench_id)
    manifests = {}
    for i, p in enumerate(pending, 1):
        if p["app"] not in manifests:
            manifests[p["app"]] = {b.id: b for b in load_manifest(p["app"]).bugs}
        bug = manifests[p["app"]].get(p["bug_id"]) if p["bug_id"] else None
        show(f"\n--- {i}/{len(pending)} ---")
        if p["finding_idx"] is None:
            show(wrap_field("MISSED BUG", bug.symptom if bug else "unknown"))
            if bug:
                show(wrap_field("  trigger", bug.trigger))
        else:
            f = p["run_result"]["findings"][p["finding_idx"]]
            show(wrap_field("FALSE ALARM", f["title"]))
            show(wrap_field("  saw", f["actual"]))
        show(wrap_field("RUN ENDED", p["run_result"]["end_reason"]))
        show(wrap_field("PROPOSED", p["proposed_cause"]))
        show(wrap_field("  why", p["rationale"]))
        question = f"Cause [{'/'.join(CAUSES)}], empty accepts {p['proposed_cause']}: "
        while (answer := ask(question).strip()) not in (*CAUSES, ""):
            pass
        db.confirm_failure_label(conn, p["label_id"], answer or p["proposed_cause"])
        conn.commit()
