import json
import re
from decimal import Decimal
from types import SimpleNamespace

import pytest

from qa.bench import runner
from qa.bench.judge import Judgment
from qa.bench.runner import build_cases, rejudge, run_benchmark
from qa.models import AgentVersion, Bug, EndReason, Manifest, RunResult, Viewport
from tests.fakes import FakeAnthropic

V = AgentVersion(name="v1-haiku", strategy="A", model="claude-haiku-5-5", effort="medium",
                 prompt_file="src/qa/prompts/agent_v1.md")


def bug(id, category="logic", viewport="desktop", split="dev", kind="planted"):
    return Bug(id=id, flag=id, category=category, difficulty="main_path", location="x", trigger="t", symptom="s",
               viewport=viewport, reached_by="f1", split=split, kind=kind)


def manifest(bugs):
    return Manifest(app="conduit", repo_url="r", commit_sha="c", host_url="http://localhost:8080",
                    sandbox_url="http://conduit:8080", ready_paths=["/"], bugs=bugs)


def test_build_cases_counts():
    m = manifest([bug(f"b{i}") for i in range(9)] + [bug("lay", category="layout", viewport="mobile")])
    cases = build_cases(m, "dev", 2)
    assert len(cases) == 24
    assert {c.viewport for c in cases if c.bug and c.bug.id == "lay"} == {Viewport.mobile}
    assert sorted(c.viewport for c in cases if c.bug is None) == ["desktop", "desktop", "mobile", "mobile"]


def test_test_split_and_preexisting_excluded_from_dev():
    m = manifest([bug("a"), bug("t", split="test"), bug("p", kind="preexisting")])
    assert [c.bug.id for c in build_cases(m, "dev", 1) if c.bug] == ["a"]


def no_findings(req, version):
    return RunResult(findings=[], end_reason=EndReason.finished, steps=1, tokens_in=1, tokens_out=1,
                     cost_usd=Decimal("0.01"), duration_s=1.0, blocked_navigations=0)


def test_every_case_starts_variant_with_its_flag(monkeypatch):
    monkeypatch.setattr(runner, "load_manifest", lambda app: manifest([bug("fav-count-stale"), bug("x")]))
    started = []
    run_benchmark("conduit", "dev", V, 1, no_findings, FakeAnthropic(), start=lambda app, b: started.append(b) or "http://localhost:8080")
    assert started == [None, None, "fav-count-stale", "x"]


def test_request_has_all_flows_in_order(monkeypatch):
    monkeypatch.setattr(runner, "load_manifest", lambda app: manifest([bug("a")]))
    seen = []
    run_benchmark("conduit", "dev", V, 1, lambda req, v: seen.append(req) or no_findings(req, v), FakeAnthropic(),
                  start=lambda app, b: "http://localhost:8080")
    req = seen[0]
    assert req.flows[0].startswith("Sign up as a new user")
    assert len(req.flows) == 4 and req.limits.max_steps == 80 and req.authorised
    assert [r.viewport for r in seen] == ["desktop", "mobile", "desktop"]


def test_output_header_records_versions(monkeypatch, tmp_path):
    monkeypatch.setattr(runner, "load_manifest", lambda app: manifest([bug("a")]))
    results = run_benchmark("conduit", "dev", V, 1, no_findings, FakeAnthropic(), start=lambda app, b: "http://localhost:8080")
    path = runner.save_results(results, runner.header("conduit", "dev", V, 1), tmp_path)
    head = json.loads(path.read_text())["header"]
    assert head["agent"]["model"] == "claude-haiku-5-5"
    assert head["judge_model"] == "claude-sonnet-5-5"
    assert len(head["prompt_sha"]) == len(head["judge_prompt_sha"]) == 12


def test_rejudge_reuses_runs(monkeypatch, tmp_path):
    monkeypatch.setattr(runner, "load_manifest", lambda app: manifest([bug("a")]))
    results = run_benchmark("conduit", "dev", V, 1, no_findings, FakeAnthropic(), start=lambda app, b: "http://localhost:8080")
    path = runner.save_results(results, runner.header("conduit", "dev", V, 1), tmp_path)
    calls = []
    monkeypatch.setattr(runner, "judge_case", lambda *a: calls.append(a) or Judgment(
        planted_found=None, planted_finding_index=None, findings=[]))
    again = rejudge(path, FakeAnthropic())
    assert len(again) == 3 and len(calls) == 3
    assert [r.run for r in again] == [r.run for r in results]


RUN_ID = "11111111-1111-1111-1111-111111111111"


def fake_api(statuses, posted, worker_sha=None, cancelled=None):
    import httpx

    polls = iter(statuses)

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["X-API-Key"] == "k"
        if request.method == "POST" and request.url.path.endswith("/cancel"):
            if cancelled is not None:
                cancelled.append(request.url.path)
            return httpx.Response(200, json={"cancelled": True})
        if request.method == "POST":
            posted.append(json.loads(request.content))
            return httpx.Response(202, json={"run_id": RUN_ID})
        if request.url.path.endswith("/findings"):
            return httpx.Response(200, json=[])
        status = next(polls)
        body = {"id": RUN_ID, "status": status, "end_reason": "finished" if status == "done" else None,
                "steps_count": 4, "tokens_in": 100, "tokens_out": 10, "cost_usd": "0.0100",
                "blocked_navigations": 0, "error": None, "worker_sha": worker_sha,
                "started_at": "2026-11-17T10:00:00+00:00", "finished_at": "2026-11-17T10:00:30+00:00"}
        return httpx.Response(200, json=body)

    return httpx.Client(base_url="http://api", transport=httpx.MockTransport(handler))


def api_request():
    from qa.models import RunRequest

    return RunRequest(target_url="http://localhost:8080", flows=["f"], agent_version="v1-haiku", authorised=True)


def test_api_executor_refuses_a_different_worker_sha():
    execute = runner.api_executor("http://api", "k", "http://conduit:8080",
                                  client=fake_api(["running", "done"], [], worker_sha="abc"), poll_s=0,
                                  expected_sha="def")
    with pytest.raises(runner.WorkerMismatch, match="abc.*def"):
        execute(api_request(), V)


def test_api_executor_refuses_a_worker_that_reports_no_sha():
    execute = runner.api_executor("http://api", "k", "http://conduit:8080",
                                  client=fake_api(["running", "done"], [], worker_sha=None), poll_s=0,
                                  expected_sha="def")
    with pytest.raises(runner.WorkerMismatch, match="too old.*rebuild with docker/build.sh"):
        execute(api_request(), V)


def test_api_executor_accepts_a_matching_worker_sha():
    execute = runner.api_executor("http://api", "k", "http://conduit:8080",
                                  client=fake_api(["running", "done"], [], worker_sha="abc"), poll_s=0,
                                  expected_sha="abc")
    assert execute(api_request(), V).error is None


def test_api_executor_polls_until_done():
    posted = []
    execute = runner.api_executor("http://api", "k", "http://conduit:8080", client=fake_api(["queued", "running", "done"], posted), poll_s=0)
    result = execute(api_request(), V)
    assert result.end_reason == EndReason.finished
    assert (result.steps, result.duration_s, str(result.run_id)) == (4, 30.0, RUN_ID)
    assert result.cost_usd == Decimal("0.0100")


def test_api_executor_rewrites_target_url():
    posted = []
    runner.api_executor("http://api", "k", "http://conduit:8080", client=fake_api(["done"], posted), poll_s=0)(api_request(), V)
    assert posted[0]["target_url"] == "http://conduit:8080/"


def test_api_executor_times_out_as_time_cap(monkeypatch):
    posted = []
    clock = iter(range(0, 10_000, 500))
    monkeypatch.setattr(runner.time, "monotonic", lambda: next(clock))
    execute = runner.api_executor("http://api", "k", "http://conduit:8080", client=fake_api(["running"] * 100, posted), poll_s=0)
    result = execute(api_request(), V)
    assert result.end_reason == EndReason.time_cap
    assert str(result.run_id) == RUN_ID


def test_failed_case_keeps_earlier_results(monkeypatch, tmp_path):
    monkeypatch.setattr(runner, "load_manifest", lambda app: manifest([bug("a")]))
    calls = []

    def flaky(req, version):
        calls.append(req)
        if len(calls) == 2:
            raise RuntimeError("network down")
        return no_findings(req, version)

    checkpoint = tmp_path / "pass.partial.jsonl"
    import pytest

    with pytest.raises(RuntimeError):
        run_benchmark("conduit", "dev", V, 1, flaky, FakeAnthropic(), start=lambda app, b: "http://localhost:8080",
                      checkpoint=checkpoint)
    lines = checkpoint.read_text().splitlines()
    assert len(lines) == 1
    assert runner.CaseResult.model_validate_json(lines[0]).case.viewport == "desktop"


def test_header_records_harness_and_benchmark_inputs():
    head = runner.header("conduit", "dev", V, 1)
    assert len(head["harness_sha"].removesuffix("+dirty")) == 40
    assert len(head["flows_sha"]) == len(head["manifest_sha"]) == 12
    assert list(head["flows"]) == ["f1", "f2", "f3", "f4"]
    assert head["limits"]["max_steps"] == 80


def test_harness_dirty_check_covers_apps(monkeypatch):
    seen = []
    monkeypatch.setattr(runner.subprocess, "run", lambda cmd, **k: seen.append(cmd) or SimpleNamespace(stdout=""))
    runner.harness_sha()
    status = next(c for c in seen if "status" in c)
    assert {"src", "benchmark", "apps"} <= set(status)


def test_api_executor_survives_an_api_restart_while_polling():
    import httpx

    inner = fake_api(["running", "done"], [])
    failures = iter([True, False, False, False])

    def handler(request):
        if request.method == "GET" and not request.url.path.endswith("/findings") and next(failures):
            raise httpx.RemoteProtocolError("Server disconnected without sending a response.")
        return inner.send(request)

    client = httpx.Client(base_url="http://api", transport=httpx.MockTransport(handler))
    result = runner.api_executor("http://api", "k", "http://conduit:8080", client=client, poll_s=0, retry_s=0)(api_request(), V)
    assert result.end_reason == EndReason.finished


def test_variant_started_with_flag_not_id(monkeypatch):
    b = bug("signup-bad-email").model_copy(update={"flag": "t01"})
    monkeypatch.setattr(runner, "load_manifest", lambda app: manifest([b]))
    started = []
    run_benchmark("conduit", "dev", V, 1, no_findings, FakeAnthropic(),
                  start=lambda app, flag: started.append(flag) or "http://localhost:8080")
    assert started == [None, None, "t01"]


def test_api_executor_fails_fast_when_run_stays_queued(monkeypatch):
    clock = iter(range(0, 10_000, 60))
    monkeypatch.setattr(runner.time, "monotonic", lambda: next(clock))
    execute = runner.api_executor("http://api", "k", "http://conduit:8080", client=fake_api(["queued"] * 100, []), poll_s=0)
    with pytest.raises(RuntimeError, match="still queued"):
        execute(api_request(), V)


def test_resume_skips_done_cases(monkeypatch):
    monkeypatch.setattr(runner, "load_manifest", lambda app: manifest([bug("a")]))
    first = run_benchmark("conduit", "dev", V, 1, no_findings, FakeAnthropic(), start=lambda a, b: "http://x")
    ran = []
    results = run_benchmark("conduit", "dev", V, 1, lambda r, v: ran.append(r) or no_findings(r, v),
                            FakeAnthropic(), start=lambda a, b: "http://x", done=first[:2])
    assert len(ran) == 1 and [r.case for r in results] == [r.case for r in first]


def test_checkpoint_round_trips_header_and_results(monkeypatch, tmp_path):
    monkeypatch.setattr(runner, "load_manifest", lambda app: manifest([bug("a")]))
    path = tmp_path / "p.partial.jsonl"
    head = runner.header("conduit", "dev", V, 1)
    runner.write_checkpoint_header(path, head)
    results = run_benchmark("conduit", "dev", V, 1, no_findings, FakeAnthropic(), start=lambda a, b: "http://x",
                            checkpoint=path)
    loaded_head, loaded = runner.load_checkpoint(path)
    assert loaded_head == json.loads(json.dumps(head, default=str))
    assert loaded_head["agent"] == V.model_dump() and loaded_head["limits"] == head["limits"]
    assert loaded == results


def test_queued_timeout_cancels_the_run(monkeypatch):
    clock = iter(range(0, 10_000, 60))
    monkeypatch.setattr(runner.time, "monotonic", lambda: next(clock))
    cancelled = []
    execute = runner.api_executor("http://api", "k", "http://conduit:8080",
                                  client=fake_api(["queued"] * 100, [], cancelled=cancelled), poll_s=0)
    with pytest.raises(RuntimeError, match="still queued"):
        execute(api_request(), V)
    assert cancelled == [f"/runs/{RUN_ID}/cancel"]


def test_interrupt_while_queued_cancels_the_run(monkeypatch):
    def interrupt(_):
        raise KeyboardInterrupt

    monkeypatch.setattr(runner.time, "sleep", interrupt)
    cancelled = []
    execute = runner.api_executor("http://api", "k", "http://conduit:8080",
                                  client=fake_api(["queued"] * 100, [], cancelled=cancelled), poll_s=1)
    with pytest.raises(KeyboardInterrupt):
        execute(api_request(), V)
    assert cancelled == [f"/runs/{RUN_ID}/cancel"]


def test_judge_inputs_sha_ignores_other_splits():
    base = runner.judge_inputs_sha(manifest([bug("a")]), "dev")
    assert len(base) == 12
    assert runner.judge_inputs_sha(manifest([bug("a"), bug("t", split="test")]), "dev") == base
    assert runner.judge_inputs_sha(manifest([bug("a"), bug("p", kind="preexisting")]), "dev") != base
    assert runner.judge_inputs_sha(manifest([bug("a"), bug("b")]), "dev") != base


def test_via_aws_puts_the_variant_in_the_request_and_starts_nothing(monkeypatch):
    monkeypatch.setattr(runner, "load_manifest", lambda app: manifest([bug("cart-link-error")]).model_copy(
        update={"app": "shop"}))
    posted = []
    execute = runner.api_executor("http://api", "k", "http://localhost:8080", client=fake_api(["done"] * 100, posted),
                                  poll_s=0)
    started = []
    run_benchmark("shop", "dev", V, 1, execute, FakeAnthropic(), variant_in_request=True,
                  start=lambda app, flag: started.append(flag) or "http://localhost:8080")
    assert started == [None, None, "cart-link-error"]
    variants = [p["app_variant"] for p in posted]
    assert {"app": "shop", "flag": None} in variants and {"app": "shop", "flag": "cart-link-error"} in variants
    assert all(p["target_url"] == "http://localhost:8080/" for p in posted)


def test_variant_stays_out_of_the_request_by_default(monkeypatch):
    seen = []
    run_benchmark("conduit", "dev", V, 1, lambda r, v: seen.append(r) or no_findings(r, v), FakeAnthropic(),
                  start=lambda a, b: "http://x")
    assert all(r.app_variant is None for r in seen)


def test_harness_sha_dirty_paths_match_build_script(monkeypatch):
    seen = []

    def fake_run(cmd, **kwargs):
        seen.append(cmd)
        return SimpleNamespace(stdout="")

    monkeypatch.setattr(runner.subprocess, "run", fake_run)
    runner.harness_sha()
    status = next(c for c in seen if c[:3] == ["git", "status", "--porcelain"])
    script = (runner.ROOT / "docker" / "build.sh").read_text()
    build_paths = re.search(r"git status --porcelain -- ([^)]+?)\)", script).group(1).split()
    assert status[status.index("--") + 1:] == build_paths
