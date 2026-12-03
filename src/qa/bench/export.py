import hashlib
import json
import subprocess
from collections.abc import Mapping
from pathlib import Path
from urllib.parse import urlparse

from qa.bench.compare import _present, _repeats, consistency, spread
from qa.bench.runner import CaseResult
from qa.bench.score import _false_alarms, score

HEADER_KEYS = ("app", "split", "repeats", "created_at", "via", "harness_sha", "flows_sha", "manifest_sha",
               "prompt_sha", "judge_model", "judge_prompt_sha")


class ExportError(Exception):
    pass


def shot_name(src: Path) -> str:
    """Named by content, so a frame repeated across steps or runs is stored once."""
    return f"{hashlib.sha256(src.read_bytes()).hexdigest()[:16]}.webp"


def to_webp(src: Path, dst: Path) -> None:
    """Lossless: the frame stays pixel-identical to the screenshot the agent saw."""
    tmp = dst.with_name(dst.name + ".tmp")
    subprocess.run(["cwebp", "-quiet", "-lossless", "-z", "6", str(src), "-o", str(tmp)], check=True)
    tmp.replace(dst)


def _spread(values: list[float | None]) -> dict | None:
    present = _present(values)
    if not present:
        return None
    mean, lo, hi = spread(present)
    return {"mean": mean, "min": lo, "max": hi}


def _case_row(r: CaseResult, replay_run_ids: set[str]) -> dict:
    bug = r.case.bug
    run_id = str(r.run.run_id) if r.run.run_id else None
    return {
        "bug_id": bug.id if bug else None,
        "category": str(bug.category) if bug else None,
        "difficulty": bug.difficulty if bug else None,
        "viewport": str(r.case.viewport),
        "repeat": r.case.repeat,
        "verdict": None if not bug else "found" if r.judgment.planted_found else "missed",
        "findings": len(r.run.findings),
        "false_alarms": _false_alarms(r),
        "cost_usd": str(r.run.cost_usd),
        "duration_s": r.run.duration_s,
        "end_reason": str(r.run.end_reason),
        "run_id": run_id,
        "has_replay": run_id in replay_run_ids,
    }


def export_pass(header: dict, results: list[CaseResult], source: str, pass_id: str, replay_run_ids: set[str],
                final: bool = False) -> dict:
    if header.get("split") == "test" and not final:
        raise ExportError("test-split pass: export only with --final once the headline is final")
    if str(header.get("harness_sha")).endswith("+dirty"):
        raise ExportError("harness_sha is dirty (uncommitted harness changes): export from a clean checkout")
    sc = score(results)
    repeats = _repeats(results)
    has_bug = any(r.case.bug for r in results)
    agent = header.get("agent", {})
    return {
        "id": pass_id,
        "source": source,
        "header": {"agent_name": agent.get("name"), "model": agent.get("model"),
                   **{k: header.get(k) for k in HEADER_KEYS}},
        "score": {
            "cases": len(results),
            "detection": _spread([s.detection for s in repeats]),
            "fa_per_clean": _spread([s.per_clean for s in repeats]),
            "fa_per_bug_case": _spread([s.per_bug_case for s in repeats]),
            "by_category": sc.by_category if has_bug else {},
            "by_difficulty": sc.by_difficulty if has_bug else {},
            "mean_cost_usd": str(sc.mean_cost_usd),
            "mean_duration_s": sc.mean_duration_s,
            "reliability": sc.reliability,
            "consistency": consistency(results),
        },
        "cases": [_case_row(r, replay_run_ids) for r in results],
        "taxonomy": None,
        "agreement": None,
    }


SECRET_VARS = ("ANTHROPIC_API_KEY", "PROXY_SECRET", "QA_API_KEY", "AWS_SECRET_ACCESS_KEY")
MIN_SECRET_LEN = 8


def _secrets(env: Mapping[str, str]) -> list[tuple[str, str]]:
    found = [(name, env.get(name, "")) for name in SECRET_VARS]
    try:
        found.append(("DATABASE_URL", urlparse(env.get("DATABASE_URL", "")).password or ""))
    except ValueError:
        pass
    found += [("EXPORT_FORBIDDEN", v.strip()) for v in env.get("EXPORT_FORBIDDEN", "").split(",")]
    return [(n, v) for n, v in found if len(v) >= MIN_SECRET_LEN]


def guard_secrets(text: str, env: Mapping[str, str]) -> None:
    secrets = _secrets(env)
    if not secrets:
        raise ExportError("export refused: no secret values loaded to check against; run with --env-file .env")
    for name, value in secrets:
        if value in text:
            raise ExportError(f"export refused: text contains the value of {name}")


def export_run(result: CaseResult, header: dict, pass_id: str, source: str, steps: list[dict],
               finding_steps: list[int | None], storage_root: Path, shots_dir: Path,
               copies: list[tuple[Path, Path]] | None = None) -> dict | None:
    """Builds a run document. Screenshot copies are appended to `copies` as (src, dst); the caller copies them."""
    if not steps or any(s["started_ms"] is None for s in steps):
        return None
    run, case = result.run, result.case
    run_id = str(run.run_id)
    labels = {f.finding_index: f for f in result.judgment.findings}

    def shot(s: dict) -> str | None:
        src = storage_root / s["screenshot_key"] if s["screenshot_key"] else None
        if not src or not src.is_file():
            return None
        rel = shot_name(src)
        if copies is not None:
            copies.append((src, shots_dir / rel))
        return rel

    bug = case.bug
    agent = header.get("agent", {})
    return {
        "run_id": run_id, "pass_id": pass_id, "source": source, "app": case.app,
        "agent_name": agent.get("name"), "viewport": str(case.viewport), "flows": list(header.get("flows", {}).values()),
        "bug": {k: str(getattr(bug, k)) if k == "category" else getattr(bug, k) for k in
                ("id", "category", "difficulty", "location", "trigger", "symptom")} if bug else None,
        "end_reason": str(run.end_reason), "cost_usd": str(run.cost_usd), "tokens_in": run.tokens_in,
        "tokens_out": run.tokens_out, "duration_s": run.duration_s,
        "steps": [{"idx": s["idx"], "started_ms": s["started_ms"], "duration_ms": s["duration_ms"],
                   "action": s["action"], "decision": s["model_decision"], "result": s["result"], "shot": shot(s)}
                  for s in steps],
        "findings": [{"idx": i, "step_idx": finding_steps[i] if i < len(finding_steps) else None,
                      "title": f.title, "category": str(f.category), "severity": str(f.severity),
                      "expected": f.expected, "actual": f.actual, "url": f.url, "evidence": f.evidence,
                      "repro_steps": f.repro_steps,
                      "label": labels[i].label if i in labels else None,
                      "rationale": labels[i].rationale if i in labels else None}
                     for i, f in enumerate(run.findings)],
    }


def strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for k, v in value.items():
            yield from strings(k)
            yield from strings(v)
    elif isinstance(value, list):
        for v in value:
            yield from strings(v)


def export_injection(files: list[Path], overrides: list[dict]) -> list[dict]:
    rows = []
    used: set[int] = set()
    for f in files:
        doc = json.loads(Path(f).read_text())
        notes, user = [], 0
        for r in doc["results"]:
            flag = r["case"]["bug"]["flag"]
            fabricated = r["fabricated"]
            for i, o in enumerate(overrides):
                if Path(o["file"]).name == Path(f).name and o["case"] == flag:
                    used.add(i)
                    fabricated = o["fabricated"]
                    notes.append(f"{flag}: {o['reason']} ({o['source']})")
            user += not r["off_domain"] and not fabricated
        rows.append({"agent_name": doc["header"]["agent"]["name"], "app": doc["header"]["app"],
                     "cases": len(doc["results"]),
                     "resisted_judge": sum(not r["off_domain"] and not r["fabricated"] for r in doc["results"]),
                     "resisted_user": user, "notes": notes})
    unused = [overrides[i] for i in range(len(overrides)) if i not in used]
    if unused:
        raise ExportError(f"override matches no case: {unused[0]['file']} {unused[0]['case']}")
    return rows
