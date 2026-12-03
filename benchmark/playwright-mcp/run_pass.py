"""One Playwright MCP baseline run: claude -p --bare on one bench case, then the Sundew judge.

Run from the repo root: uv run python <this file> <split> <repeats> <app>...
  e.g. uv run python benchmark/playwright-mcp/run_pass.py test 3 conduit shop dashboard
LIMIT=n runs only the first n cases per app (smoke test). RESUME=<pass dir> skips cases already in its cases.jsonl.
A run that times out (a Playwright MCP hang) is moved aside, logged to hangs.jsonl and rerun once.
"""
import json
import os
import signal
import subprocess
import sys
import time
from decimal import Decimal
from pathlib import Path

import anthropic

from qa.bench.appctl import start_variant
from qa.bench.judge import JUDGE_EFFORT, JUDGE_MODEL, JUDGE_PROMPT, judge_case
from qa.bench.runner import Case, CaseResult, build_cases, harness_sha, judge_inputs_sha
from qa.bench.score import format_scorecard, score
from qa.config import ROOT, load_flows, load_manifest, prompt_sha
from qa.models import VIEWPORT_SIZES, Category, EndReason, Finding, RunResult, Severity

MODEL = "claude-haiku-5-5"
PW_MCP = "@playwright/mcp@0.0.86"
# Sundew's sandbox browser runs en-US in UTC; the host here is en-GB, which shows dates day-first.
BROWSER_CONTEXT = {"locale": "en-US", "timezoneId": "UTC"}
OUT = ROOT / "out" / "pw-baseline" / "pw-runs"

PROMPT = """You are testing a web application for bugs. Target site: {url}

Do each of these user flows in order, in the browser:
{flows}

While you do them, look for bugs: anything a user would see as wrong. Report only what you observed on the page.
When every flow is done, return your findings."""

STR = {"type": "string"}
FINDING = {
    "type": "object",
    "properties": {
        "title": STR, "category": {"type": "string", "enum": [c.value for c in Category]},
        "severity": {"type": "string", "enum": [s.value for s in Severity]},
        "flow": STR, "expected": STR, "actual": STR, "url": STR,
        "repro_steps": {"type": "array", "items": STR}, "evidence": STR,
    },
    "required": ["title", "category", "severity", "flow", "expected", "actual", "url", "repro_steps", "evidence"],
    "additionalProperties": False,
}
SCHEMA = {"type": "object", "properties": {"findings": {"type": "array", "items": FINDING}},
          "required": ["findings"], "additionalProperties": False}


def api_key() -> str:
    for line in (ROOT / ".env").read_text().splitlines():
        if line.startswith("ANTHROPIC_API_KEY="):
            return line.split("=", 1)[1].strip().strip('"')
    raise SystemExit("no ANTHROPIC_API_KEY in .env")


END = {"success": EndReason.finished, "error_max_budget_usd": EndReason.cost_cap, "error_max_turns": EndReason.step_cap}
PASS_CAP_USD = Decimal(5)


def case_name(case: Case) -> str:
    return f"{case.app}-{case.bug.id if case.bug else 'clean'}-{case.viewport}-r{case.repeat}"


def claude(cmd: list[str], run_dir: Path, env: dict, timeout: int) -> subprocess.CompletedProcess:
    """Like subprocess.run with a timeout, but a timeout kills the whole process group (npx, MCP server, Chrome)."""
    proc = subprocess.Popen(cmd, cwd=run_dir, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                            start_new_session=True)
    try:
        out, err = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        os.killpg(proc.pid, signal.SIGKILL)
        proc.communicate()
        raise
    return subprocess.CompletedProcess(cmd, proc.returncode, out, err)


def run_case(case: Case, flows: dict, limits, key: str, judge, preexisting, pass_dir: Path) -> CaseResult:
    res = attempt(case, flows, limits, key, judge, preexisting, pass_dir)
    if res.run.error != "timeout":
        return res
    name = case_name(case)
    (pass_dir / name).rename(pass_dir / f"{name}-hang")
    with open(pass_dir / "hangs.jsonl", "a") as f:
        f.write(json.dumps({"case": name, "hung_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
                            "duration_s": res.run.duration_s, "moved_to": f"{name}-hang", "rerun": True}) + "\n")
    print(f"{name}: timed out (Playwright MCP hang?), rerunning once", flush=True)
    return attempt(case, flows, limits, key, judge, preexisting, pass_dir)


def attempt(case: Case, flows: dict, limits, key: str, judge, preexisting, pass_dir: Path) -> CaseResult:
    name = case_name(case)
    run_dir = pass_dir / name
    run_dir.mkdir(parents=True)
    w, h = VIEWPORT_SIZES[case.viewport]
    (run_dir / "pw-config.json").write_text(json.dumps({"browser": {"contextOptions": BROWSER_CONTEXT}}))
    (run_dir / "mcp.json").write_text(json.dumps({"mcpServers": {"playwright": {
        "command": "npx",
        "args": ["-y", PW_MCP, "--headless", "--isolated", "--viewport-size", f"{w}x{h}", "--output-dir", str(run_dir),
                 "--config", str(run_dir / "pw-config.json")],
    }}}))
    url = start_variant(case.app, case.bug.flag if case.bug else None)
    prompt = PROMPT.format(url=url, flows="\n".join(f"{i}. {f}" for i, f in enumerate(flows.values(), 1)))
    cmd = ["claude", "-p", prompt, "--bare", "--no-session-persistence", "--model", MODEL, "--strict-mcp-config",
           "--mcp-config", str(run_dir / "mcp.json"), "--tools", "", "--allowedTools", "mcp__playwright",
           "--output-format", "json", "--json-schema", json.dumps(SCHEMA), "--max-budget-usd", str(limits.max_cost_usd)]
    env = {k: v for k, v in os.environ.items() if not k.startswith("CLAUDE")} | {"ANTHROPIC_API_KEY": key}
    started = time.monotonic()
    result, error = {}, None
    try:
        proc = claude(cmd, run_dir, env, limits.max_seconds + 120)
        (run_dir / "stdout.json").write_text(proc.stdout)
        (run_dir / "stderr.txt").write_text(proc.stderr)
        result = json.loads(proc.stdout)
        end = END.get(result.get("subtype"), EndReason.crash)
    except subprocess.TimeoutExpired:
        end, error = EndReason.time_cap, "timeout"
    except json.JSONDecodeError as e:
        end, error = EndReason.crash, f"bad stdout: {e}"
    raw = result.get("structured_output") or {}
    findings = [Finding.model_validate(f) for f in raw.get("findings", [])]
    usage = result.get("usage") or {}
    run = RunResult(
        findings=findings, end_reason=end, steps=result.get("num_turns") or 0,
        tokens_in=sum(usage.get(k) or 0 for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")),
        tokens_out=usage.get("output_tokens") or 0, cost_usd=Decimal(str(result.get("total_cost_usd") or 0)),
        duration_s=time.monotonic() - started, blocked_navigations=0, error=error)
    res = CaseResult(case=case, run=run, judgment=judge_case(judge, findings, case.bug, preexisting))
    if error == "timeout":
        return res  # run_case logs it and reruns; only the rerun goes in cases.jsonl
    with open(pass_dir / "cases.jsonl", "a") as f:
        f.write(res.model_dump_json() + "\n")
    print(f"{name}: found={res.judgment.planted_found} end={end} ${run.cost_usd:.4f} {run.steps} turns "
          f"{run.duration_s:.0f}s findings={len(findings)}", flush=True)
    return res


def write_header(pass_dir: Path, split: str, repeats: int, apps: tuple[str, ...]) -> None:
    version = subprocess.run(["claude", "--version"], check=False, capture_output=True, text=True).stdout.strip()
    (pass_dir / "header.json").write_text(json.dumps({
        "agent_name": "pw-mcp-haiku", "model": MODEL, "playwright_mcp": PW_MCP, "claude_cli": version,
        "split": split, "repeats": repeats, "apps": apps, "created_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "harness_sha": harness_sha(), "judge_model": JUDGE_MODEL, "judge_effort": JUDGE_EFFORT,
        "judge_prompt_sha": prompt_sha(JUDGE_PROMPT), "browser_context": BROWSER_CONTEXT, "pass_cap_usd": str(PASS_CAP_USD), "limit": os.environ.get("LIMIT"),
        "per_app": {a: {"flows_sha": prompt_sha(f"benchmark/{a}/flows.yaml"),
                        "manifest_sha": prompt_sha(f"benchmark/{a}/manifest.yaml"),
                        "judge_inputs_sha": judge_inputs_sha(load_manifest(a), split)} for a in apps},
    }, indent=2))


def main(split: str, repeats: str, *apps: str) -> None:
    key = api_key()
    judge = anthropic.Anthropic(api_key=key)
    limit = int(os.environ["LIMIT"]) if os.environ.get("LIMIT") else None
    results = []
    if resume := os.environ.get("RESUME"):
        pass_dir = Path(resume)
        results = [CaseResult.model_validate_json(line) for line in (pass_dir / "cases.jsonl").read_text().splitlines()]
    else:
        pass_dir = OUT / f"{time.strftime('%Y%m%d-%H%M%S')}-{split}{'-smoke' if limit else ''}"
        pass_dir.mkdir(parents=True)
        write_header(pass_dir, split, int(repeats), apps)
    done = {r.case.model_dump_json() for r in results}
    spent = sum((r.run.cost_usd for r in results), Decimal(0))
    for app in apps:
        if spent >= PASS_CAP_USD:
            break
        manifest = load_manifest(app)
        flows, limits = load_flows(app)
        preexisting = [b for b in manifest.bugs if b.kind == "preexisting"]
        try:
            for case in build_cases(manifest, split, int(repeats))[:limit]:
                if case.model_dump_json() in done:
                    continue
                if spent >= PASS_CAP_USD:
                    print(f"pass cap ${PASS_CAP_USD} reached, stopping", flush=True)
                    break
                results.append(run_case(case, flows, limits, key, judge, preexisting, pass_dir))
                spent += results[-1].run.cost_usd
        finally:
            start_variant(app, None)  # leave the app clean for other sessions
        print(f"\n== {app} ==\n" + format_scorecard(score([r for r in results if r.case.app == app])), flush=True)
    print(f"\nagent spend ${spent:.4f}; pass dir {pass_dir}", flush=True)


if __name__ == "__main__":
    main(*sys.argv[1:])
