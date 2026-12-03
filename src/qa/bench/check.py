import random
import textwrap
from dataclasses import dataclass

from qa import db
from qa.config import load_manifest
from qa.models import Finding

STRATA = ("found", "missed", "false_alarm", "preexisting")
VERDICT_LABELS = ("found", "missed")
FINDING_LABELS = ("planted", "preexisting", "false_alarm")


@dataclass(frozen=True)
class CheckUnit:
    judgment_id: int
    finding_idx: int | None
    judge_label: str
    app: str
    bug_id: str | None
    findings: tuple[Finding, ...]


def units(rows: list[dict]) -> list[CheckUnit]:
    out = []
    for r in rows:
        findings = tuple(Finding.model_validate(f) for f in r["run_result"]["findings"])
        pairs = [(None, r["verdict"])] if r["verdict"] else []
        pairs += [(x["finding_index"], x["label"]) for x in r["labels"] if x["label"] != "planted"]
        out += [CheckUnit(r["judgment_id"], idx, label, r["app"], r["bug_id"], findings) for idx, label in pairs]
    return out


def sample(pool: list[CheckUnit], checked: set[tuple[int, int | None]], n: int, seed: int = 0) -> list[CheckUnit]:
    rng = random.Random(seed)
    strata = []
    for s in STRATA:
        members = [u for u in pool if u.judge_label == s and (u.judgment_id, u.finding_idx) not in checked]
        rng.shuffle(members)
        strata.append(members)
    picked = []
    while len(picked) < n and any(strata):
        for members in strata:
            if members and len(picked) < n:
                picked.append(members.pop())
    rng.shuffle(picked)
    return picked


def agreement(checks: list[dict]) -> dict[str, tuple[int, int]]:
    out: dict[str, tuple[int, int]] = {}
    for c in checks:
        agreed = c["judge_label"] == c["human_label"]
        for key in ("overall", c["judge_label"]):
            a, t = out.get(key, (0, 0))
            out[key] = (a + agreed, t + 1)
    return out or {"overall": (0, 0)}


def wrap_field(label: str, text: str) -> str:
    return textwrap.fill(text, 110, initial_indent=f"{label:<14}", subsequent_indent=" " * 14, break_on_hyphens=False)


def label_session(conn, to_label: list[CheckUnit], ask=input, show=print) -> None:
    manifests = {}
    for i, u in enumerate(to_label, 1):
        if u.app not in manifests:
            manifests[u.app] = {b.id: b for b in load_manifest(u.app).bugs}
        bug = manifests[u.app].get(u.bug_id) if u.bug_id else None
        show(f"\n--- {i}/{len(to_label)} ---")
        if bug:
            show(wrap_field("PLANTED BUG", bug.symptom))
            show(wrap_field("  trigger", bug.trigger))
        else:
            show(wrap_field("PLANTED BUG", "none (clean run)"))
        shown = [(j, f) for j, f in enumerate(u.findings) if u.finding_idx in (None, j)]
        if not u.findings:
            show(wrap_field("FINDINGS", "none reported"))
        for j, f in shown:
            show(wrap_field(f"FINDING {j}", f.title))
            show(wrap_field("  saw", f.actual))
        if u.finding_idx is not None:
            show("KNOWN UPSTREAM BUGS (answer preexisting if the finding is one of these):")
            for b in manifests[u.app].values():
                if b.kind == "preexisting":
                    show(wrap_field("  -", b.symptom))
        if u.finding_idx is None:
            question, allowed = "Was the planted bug found? [found/missed]: ", VERDICT_LABELS
        else:
            question, allowed = f"Label for finding #{u.finding_idx} [planted/preexisting/false_alarm]: ", FINDING_LABELS
        while (answer := ask(question).strip()) not in allowed:
            pass
        db.insert_human_check(conn, u.judgment_id, u.finding_idx, u.judge_label, answer)
        conn.commit()
