import contextlib
import functools
import hashlib
import json
import subprocess
import time
from collections.abc import Callable
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from uuid import UUID

import httpx
from playwright.sync_api import sync_playwright
from pydantic import BaseModel

from qa.agent.browser import new_session
from qa.agent.loop import run_agent
from qa.bench.appctl import start_variant
from qa.bench.judge import JUDGE_EFFORT, JUDGE_MODEL, JUDGE_PROMPT, Judgment, judge_case
from qa.config import ROOT, load_flows, load_manifest, prompt_sha
from qa.models import AgentVersion, AppVariant, Bug, EndReason, Finding, Manifest, RunRequest, RunResult, Viewport

Executor = Callable[[RunRequest, AgentVersion], RunResult]


class Case(BaseModel):
    app: str
    bug: Bug | None
    viewport: Viewport
    repeat: int


class CaseResult(BaseModel):
    case: Case
    run: RunResult
    judgment: Judgment


def build_cases(manifest: Manifest, split: str, repeats: int) -> list[Case]:
    bugs = [b for b in manifest.bugs if b.split == split and b.kind == "planted"]
    cases = []
    for repeat in range(repeats):
        cases += [Case(app=manifest.app, bug=None, viewport=v, repeat=repeat) for v in Viewport]
        cases += [Case(app=manifest.app, bug=b, viewport=b.viewport, repeat=repeat) for b in bugs]
    return cases


def local_executor(req: RunRequest, version: AgentVersion) -> RunResult:
    import anthropic

    with sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            session = new_session(browser, str(req.target_url), req.viewport, network_log=version.network_log)
            return run_agent(req, version, session, anthropic.Anthropic())
        finally:
            browser.close()


POLL_GRACE_S = 120
QUEUED_TIMEOUT_S = 300  # a run still queued this long means no worker is taking it
GET_ATTEMPTS = 10  # rides out an API restart (~10-20 s) without losing the case


class WorkerMismatch(RuntimeError):
    pass


def api_executor(base_url: str, api_key: str, target_url: str, client: httpx.Client | None = None,
                 poll_s: float = 3, retry_s: float = 2, expected_sha: str | None = None) -> Executor:
    """Run cases through the deployed path: API -> queue -> worker -> sandbox. The target URL is rewritten to the
    name the sandbox reaches the app by on the Docker network."""
    http = client or httpx.Client(base_url=base_url, timeout=30)
    headers = {"X-API-Key": api_key}

    def get(path: str):
        for attempt in range(GET_ATTEMPTS):
            try:
                resp = http.get(path, headers=headers)
                if resp.status_code < 500:
                    return resp.raise_for_status().json()
            except httpx.TransportError:
                if attempt == GET_ATTEMPTS - 1:
                    raise
            time.sleep(retry_s)
        resp.raise_for_status()

    def execute(req: RunRequest, version: AgentVersion) -> RunResult:
        body = RunRequest.model_validate(req.model_dump() | {"target_url": target_url}).model_dump(mode="json")
        resp = http.post("/runs", json=body, headers=headers)
        resp.raise_for_status()
        run_id = UUID(resp.json()["run_id"])
        posted_at = time.monotonic()
        deadline = posted_at + req.limits.max_seconds + POLL_GRACE_S
        run = {"status": "queued"}
        try:
            while time.monotonic() < deadline:
                run = get(f"/runs/{run_id}")
                if expected_sha and run["status"] != "queued" and run.get("worker_sha") != expected_sha:
                    got = run.get("worker_sha") or "no sha (worker too old to report a sha)"
                    raise WorkerMismatch(f"run {run_id} ran on worker image {got}, this pass is "
                                         f"{expected_sha}: rebuild with docker/build.sh")
                if run["status"] == "done":
                    break
                if run["status"] == "queued" and time.monotonic() - posted_at > QUEUED_TIMEOUT_S:
                    raise RuntimeError(f"run {run_id} still queued after {QUEUED_TIMEOUT_S}s: is the worker running?")
                time.sleep(poll_s)
            else:
                return RunResult(findings=[], end_reason=EndReason.time_cap, steps=0, tokens_in=0, tokens_out=0,
                                 cost_usd=Decimal(0), duration_s=float(req.limits.max_seconds + POLL_GRACE_S),
                                 blocked_navigations=0, error="no result before the poll deadline", run_id=run_id)
        except BaseException:
            if run["status"] == "queued":  # a run left queued would be claimed by a later worker, on whatever app is up then
                with contextlib.suppress(Exception):
                    http.post(f"/runs/{run_id}/cancel", headers=headers)
            raise
        findings = get(f"/runs/{run_id}/findings")
        started, finished = (datetime.fromisoformat(run[k]) for k in ("started_at", "finished_at"))
        return RunResult(
            findings=[Finding.model_validate(f) for f in findings], end_reason=run["end_reason"],
            steps=run["steps_count"], tokens_in=run["tokens_in"], tokens_out=run["tokens_out"],
            cost_usd=Decimal(str(run["cost_usd"])), duration_s=(finished - started).total_seconds(),
            blocked_navigations=run["blocked_navigations"], error=run["error"], run_id=run_id,
            worker_sha=run.get("worker_sha"),
        )

    return execute


def _preexisting(manifest: Manifest) -> list[Bug]:
    return [b for b in manifest.bugs if b.kind == "preexisting"]


def run_benchmark(
    app: str, split: str, version: AgentVersion, repeats: int, executor: Executor, judge_client, start=start_variant,
    on_case: Callable[[CaseResult], None] = lambda r: None, checkpoint: Path | None = None,
    done: list[CaseResult] = (), variant_in_request: bool = False,
) -> list[CaseResult]:
    """Run every case. With `checkpoint`, each finished case is appended there as a JSON line at once, so a
    failure part-way through keeps the runs already paid for. With `variant_in_request` the app variant travels in the
    request (the sandbox task starts the app itself) and `start` only names the URL. Cases equal to a `done` case are not re-run."""
    manifest = load_manifest(app)
    flows, limits = load_flows(app)
    results = []
    finished = {r.case.model_dump_json(): r for r in done}
    for case in build_cases(manifest, split, repeats):
        if (prior := finished.get(case.model_dump_json())) is not None:
            results.append(prior)
            continue
        target = start(app, case.bug.flag if case.bug else None)
        req = RunRequest(target_url=target, flows=list(flows.values()), viewport=case.viewport, limits=limits,
                         agent_version=version.name, authorised=True,
                         app_variant=AppVariant(app=app, flag=case.bug.flag if case.bug else None)
                         if variant_in_request else None)
        run = executor(req, version)
        judgment = judge_case(judge_client, run.findings, case.bug, _preexisting(manifest))
        results.append(CaseResult(case=case, run=run, judgment=judgment))
        if checkpoint:
            with checkpoint.open("a") as f:
                f.write(results[-1].model_dump_json() + "\n")
        on_case(results[-1])
    return results


class ResumeError(Exception):
    pass


def write_checkpoint_header(path: Path, head: dict) -> None:
    path.write_text(json.dumps({"header": head}, default=str) + "\n")


def load_checkpoint(path: Path) -> tuple[dict, list[CaseResult]]:
    first, *rest = path.read_text().splitlines()
    return json.loads(first)["header"], [CaseResult.model_validate_json(line) for line in rest]


def harness_sha() -> str:
    """The code that produced a score: tool definitions, loop, judge template and scorer all live in git."""
    run = functools.partial(subprocess.run, cwd=ROOT, capture_output=True, text=True)
    sha = run(["git", "rev-parse", "HEAD"]).stdout.strip() or "unknown"
    dirty = run(["git", "status", "--porcelain", "--", "src", "benchmark", "apps", "migrations", "docker"]).stdout.strip()
    return f"{sha}+dirty" if dirty else sha


def judge_inputs_sha(manifest: Manifest, split: str) -> str:
    """The only manifest parts a judgment reads: this split's planted entries and every preexisting entry."""
    entries = [b.model_dump(mode="json") for b in manifest.bugs
               if b.kind == "preexisting" or (b.kind == "planted" and b.split == split)]
    return hashlib.sha256(json.dumps(entries, sort_keys=True).encode()).hexdigest()[:12]


def header(app: str, split: str, version: AgentVersion, repeats: int) -> dict:
    flows, limits = load_flows(app)
    return {
        "app": app, "split": split, "repeats": repeats, "created_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "agent": version.model_dump(), "prompt_sha": prompt_sha(version.prompt_file),
        "judge_model": JUDGE_MODEL, "judge_effort": JUDGE_EFFORT, "judge_prompt_sha": prompt_sha(JUDGE_PROMPT),
        "harness_sha": harness_sha(),
        "flows_sha": prompt_sha(f"benchmark/{app}/flows.yaml"),
        "manifest_sha": prompt_sha(f"benchmark/{app}/manifest.yaml"),
        "judge_inputs_sha": judge_inputs_sha(load_manifest(app), split),
        "flows": flows, "limits": limits.model_dump(mode="json"),
    }


def save_results(results: list[CaseResult], head: dict, out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{time.strftime('%Y%m%d-%H%M%S')}-{head['agent']['name']}.json"
    path.write_text(json.dumps({"header": head, "results": [r.model_dump(mode="json") for r in results]}, indent=2))
    return path


def load_results(path: Path) -> tuple[dict, list[CaseResult]]:
    data = json.loads(path.read_text())
    return data["header"], [CaseResult.model_validate(r) for r in data["results"]]


def rejudged_header(head: dict, source: str) -> dict:
    """Header for a rejudged file: provenance of the judge that actually ran, original values kept aside."""
    keys = ("manifest_sha", "judge_prompt_sha", "judge_model")
    return head | {
        "manifest_sha": prompt_sha(f"benchmark/{head['app']}/manifest.yaml"),
        "judge_prompt_sha": prompt_sha(JUDGE_PROMPT),
        "judge_model": JUDGE_MODEL,
        "judge_inputs_sha": judge_inputs_sha(load_manifest(head["app"]), head["split"]),
        "rejudged_from": source,
        "original": {k: head.get(k) for k in keys},
    }


def rejudge(path: Path, judge_client) -> list[CaseResult]:
    """Re-run only the judge over saved runs, with the current manifest (e.g. after logging preexisting bugs)."""
    head, results = load_results(path)
    pre = _preexisting(load_manifest(head["app"]))
    return [r.model_copy(update={"judgment": judge_case(judge_client, r.run.findings, r.case.bug, pre)})
            for r in results]
