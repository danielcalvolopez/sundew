import json
from typing import Literal

from pydantic import BaseModel

from qa.config import ROOT
from qa.models import Bug, Finding

JUDGE_MODEL = "claude-sonnet-5-5"
JUDGE_EFFORT = "medium"
JUDGE_PROMPT = "src/qa/prompts/judge_v1.md"
MAX_TOKENS = 16_000
ATTEMPTS = 2


class FindingLabel(BaseModel):
    finding_index: int
    label: Literal["planted", "preexisting", "false_alarm"]
    matched_bug_id: str | None
    rationale: str


class Judgment(BaseModel):
    planted_found: bool | None
    planted_finding_index: int | None
    findings: list[FindingLabel]


class JudgeError(Exception):
    pass


def _bug_json(bug: Bug) -> str:
    return json.dumps(bug.model_dump(mode="json", include={"id", "trigger", "location", "category", "symptom"}))


def _prompt(findings: list[Finding], active_bug: Bug | None, preexisting: list[Bug]) -> str:
    numbered = [{"index": i} | f.model_dump(mode="json", exclude={"screenshot_key", "confirmed"})
                for i, f in enumerate(findings)]
    return (
        f"<bug>{_bug_json(active_bug) if active_bug else 'none (clean run)'}</bug>\n"
        f"<preexisting>[{', '.join(_bug_json(b) for b in preexisting)}]</preexisting>\n"
        f"<findings>{json.dumps(numbered)}</findings>"
    )


def _check(j: Judgment, n_findings: int, clean: bool) -> Judgment:
    if sorted(label.finding_index for label in j.findings) != list(range(n_findings)):
        raise JudgeError("every finding needs exactly one label")
    has_planted = any(label.label == "planted" for label in j.findings)
    if clean:
        if has_planted:
            raise JudgeError("clean run cannot have a planted label")
        return j.model_copy(update={"planted_found": None, "planted_finding_index": None})
    if j.planted_found != has_planted:
        raise JudgeError("planted_found disagrees with the labels")
    return j


def judge_case(client, findings: list[Finding], active_bug: Bug | None, preexisting: list[Bug]) -> Judgment:
    clean = active_bug is None
    if not findings:
        return Judgment(planted_found=None if clean else False, planted_finding_index=None, findings=[])
    system = (ROOT / JUDGE_PROMPT).read_text()
    error = None
    for _ in range(ATTEMPTS):
        resp = client.messages.parse(
            model=JUDGE_MODEL,
            max_tokens=MAX_TOKENS,
            system=system,
            messages=[{"role": "user", "content": _prompt(findings, active_bug, preexisting)}],
            output_config={"effort": JUDGE_EFFORT},
            output_format=Judgment,
        )
        try:
            if resp.parsed_output is None:  # refused or unparseable reply
                raise JudgeError("judge reply did not parse")
            return _check(resp.parsed_output, len(findings), clean)
        except JudgeError as e:
            error = e
    raise JudgeError(f"judge failed after {ATTEMPTS} attempts: {error}")
