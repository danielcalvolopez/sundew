import contextlib
import json
from decimal import Decimal
from types import SimpleNamespace

import pytest

from qa import cli
from qa.bench import runner
from qa.models import EndReason, RunResult


@pytest.fixture(autouse=True)
def shared_playwright(monkeypatch, browser):
    """Reuse the session browser: a second sync_playwright in the same thread is not allowed."""
    shared = SimpleNamespace(new_context=browser.new_context, close=lambda: None)
    fake = SimpleNamespace(chromium=SimpleNamespace(launch=lambda: shared))
    monkeypatch.setattr(cli, "sync_playwright", lambda: contextlib.nullcontext(fake))


def test_agent_run_wires_args(monkeypatch, capsys, tmp_path):
    seen = {}

    def fake_run(req, version, session, client, on_step):
        seen["req"], seen["version"] = req, version
        return RunResult(findings=[], end_reason=EndReason.finished, steps=1, tokens_in=1, tokens_out=1,
                         cost_usd=Decimal("0.01"), duration_s=1.0, blocked_navigations=0)

    monkeypatch.setattr(cli, "run_agent", fake_run)
    monkeypatch.setattr(cli, "OUT", tmp_path)
    monkeypatch.setattr(cli, "make_client", lambda: None)
    code = cli.main([
        "agent", "run", "--url", "http://localhost:8080", "--flow", "a", "--flow", "b",
        "--agent", "v1-haiku", "--viewport", "mobile", "--max-steps", "5",
    ])
    assert code == 0
    req = seen["req"]
    assert req.flows == ["a", "b"]
    assert req.viewport == "mobile"
    assert req.limits.max_steps == 5
    assert seen["version"].name == "v1-haiku"
    assert RunResult.model_validate(json.loads(capsys.readouterr().out)).end_reason == EndReason.finished
    assert list(tmp_path.glob("runs/*/steps.jsonl"))


def test_crash_exit_code(monkeypatch, capsys, tmp_path):
    monkeypatch.setattr(cli, "run_agent", lambda *a, **k: RunResult(
        findings=[], end_reason=EndReason.crash, steps=0, tokens_in=0, tokens_out=0, cost_usd=Decimal(0),
        duration_s=0.1, blocked_navigations=0, error="boom"))
    monkeypatch.setattr(cli, "OUT", tmp_path)
    monkeypatch.setattr(cli, "make_client", lambda: None)
    assert cli.main(["agent", "run", "--url", "http://x", "--flow", "a", "--agent", "v1-haiku"]) == 1


CLEAN = "1" * 40


@pytest.fixture
def resume_env(monkeypatch, tmp_path):
    from tests.fakes import FakeAnthropic
    from tests.unit.test_runner import V, bug, manifest, no_findings

    real_header = runner.header
    monkeypatch.setattr(runner, "harness_sha", lambda: CLEAN)
    monkeypatch.setattr(runner, "load_manifest", lambda app: manifest([bug("a")]))
    monkeypatch.setattr(cli, "OUT", tmp_path)
    monkeypatch.setattr(cli, "make_client", lambda: FakeAnthropic())
    monkeypatch.setattr(runner, "local_executor", no_findings)
    real_run = runner.run_benchmark
    monkeypatch.setattr(runner, "run_benchmark", lambda *a, **k: real_run(*a, start=lambda app, f: "http://x", **k))
    return SimpleNamespace(path=tmp_path / "p.partial.jsonl", head=real_header("conduit", "dev", V, 1) | {"via": "local"}, V=V,
                           bug=bug, manifest=manifest, no_findings=no_findings)


def run_resume(path):
    return cli.main(["bench", "run", "--app", "conduit", "--agent", "v1-haiku", "--resume", str(path)])


@pytest.mark.parametrize("key,value", [
    ("harness_sha", "0" * 40), ("manifest_sha", "x"), ("flows_sha", "x"), ("prompt_sha", "x"),
    ("judge_prompt_sha", "x"), ("repeats", 5), ("split", "test"),
    ("agent", {"name": "other"}), ("via", "api"),
])
def test_resume_refuses_a_different_setup(resume_env, key, value):
    runner.write_checkpoint_header(resume_env.path, resume_env.head | {key: value})
    with pytest.raises(runner.ResumeError, match=key):
        run_resume(resume_env.path)


@pytest.mark.parametrize("side", ["stored", "current"])
def test_resume_refuses_a_dirty_harness(resume_env, monkeypatch, side):
    dirty = CLEAN + "+dirty"
    if side == "current":
        monkeypatch.setattr(runner, "harness_sha", lambda: dirty)
    runner.write_checkpoint_header(resume_env.path, resume_env.head | ({"harness_sha": dirty} if side == "stored" else {}))
    with pytest.raises(runner.ResumeError, match="harness_sha.*dirty"):
        run_resume(resume_env.path)


def test_resume_runs_only_remaining_cases_and_finishes(resume_env, tmp_path):
    runner.write_checkpoint_header(resume_env.path, resume_env.head)
    first = runner.run_benchmark("conduit", "dev", resume_env.V, 1, resume_env.no_findings, cli.make_client(),
                                 checkpoint=resume_env.path)
    resume_env.path.write_text("".join(resume_env.path.read_text().splitlines(True)[:2]))
    assert run_resume(resume_env.path) == 0
    assert not resume_env.path.exists()
    saved = list((tmp_path / "bench").glob("*-v1-haiku.json"))
    assert len(saved) == 1
    _, results = runner.load_results(saved[0])
    assert results == first


def test_rejudge_header_carries_current_provenance_and_keeps_the_old(monkeypatch, tmp_path):
    from qa.bench.judge import Judgment

    monkeypatch.setattr(runner, "load_manifest", lambda app: manifest_for_rejudge())
    monkeypatch.setattr(cli, "OUT", tmp_path)
    monkeypatch.setattr(cli, "make_client", lambda: None)
    monkeypatch.setattr(runner, "judge_case", lambda *a: Judgment(planted_found=None, planted_finding_index=None, findings=[]))
    monkeypatch.setattr(runner, "prompt_sha", lambda f: "newsha")
    old = {"manifest_sha": "oldm", "judge_prompt_sha": "oldj", "judge_model": "old-model", "app": "conduit",
           "split": "dev", "agent": {"name": "v1"}}
    src = tmp_path / "in.json"
    src.write_text(json.dumps({"header": old, "results": []}))
    assert cli.main(["bench", "rejudge", str(src)]) == 0
    head = json.loads(next((tmp_path / "bench").glob("*.json")).read_text())["header"]
    assert head["manifest_sha"] == head["judge_prompt_sha"] == "newsha"
    assert head["judge_model"] == runner.JUDGE_MODEL
    assert head["rejudged_from"] == str(src)
    assert head["original"] == {"manifest_sha": "oldm", "judge_prompt_sha": "oldj", "judge_model": "old-model"}


def manifest_for_rejudge():
    from tests.unit.test_runner import bug, manifest

    return manifest([bug("a")])


@pytest.mark.parametrize("command", ["check", "diagnose", "confirm"])
def test_unknown_bench_id_exits_2(monkeypatch, capsys, command):
    from qa import db

    monkeypatch.setattr(db, "connect", lambda: contextlib.nullcontext(SimpleNamespace(
        execute=lambda *a, **k: SimpleNamespace(fetchone=lambda: None))))
    assert cli.main(["bench", command, "--bench-id", "99"]) == 2
    assert "no benchmark run with id 99" in capsys.readouterr().err


def test_rejudge_help_says_it_writes_to_postgres(capsys):
    with pytest.raises(SystemExit):
        cli.main(["bench", "rejudge", "--help"])
    assert "benchmark_runs" in capsys.readouterr().out


def test_bench_run_via_api_refuses_a_dirty_harness(monkeypatch):
    monkeypatch.setattr(runner, "harness_sha", lambda: "a" * 40 + "+dirty")
    with pytest.raises(runner.WorkerMismatch, match="dirty"):
        cli.main(["bench", "run", "--app", "conduit", "--agent", "v1-haiku", "--via", "api"])


def fake_bench_db(monkeypatch, header):
    from qa import db

    monkeypatch.setattr(db, "connect", lambda: contextlib.nullcontext(object()))
    monkeypatch.setattr(db, "benchmark_split", lambda conn, b: header["split"])
    monkeypatch.setattr(db, "benchmark_header", lambda conn, b: header)
    monkeypatch.setattr(cli, "load_manifest", lambda app: manifest_for_rejudge())


@pytest.mark.parametrize("command", ["check", "diagnose", "confirm"])
def test_check_refuses_stale_judgments(monkeypatch, capsys, command):
    fake_bench_db(monkeypatch, {"app": "conduit", "split": "dev", "judge_inputs_sha": "stale0000000"})
    assert cli.main(["bench", command, "--bench-id", "7"]) == 2
    assert ("benchmark run 7 was judged before the manifest's preexisting or planted entries changed; "
            "run: sundew bench rejudge <its file>, then use the new id") in capsys.readouterr().err


def test_check_says_how_many_are_already_labelled(monkeypatch, capsys):
    from qa import db
    from qa.bench import check

    head = {"app": "conduit", "split": "dev"}
    head["judge_inputs_sha"] = runner.judge_inputs_sha(manifest_for_rejudge(), "dev")
    fake_bench_db(monkeypatch, head)
    monkeypatch.setattr(db, "judgment_rows", lambda conn, ids: [])
    monkeypatch.setattr(db, "human_checks", lambda conn, ids: [{"judgment_id": 1, "finding_idx": None},
                                                               {"judgment_id": 2, "finding_idx": 0}])
    monkeypatch.setattr(check, "units", lambda rows: [])
    monkeypatch.setattr(check, "label_session", lambda *a, **k: None)
    monkeypatch.setattr(check, "agreement", lambda checks: {})
    assert cli.main(["bench", "check", "--bench-id", "7", "--n", "5"]) == 0
    assert "2 already labelled for these passes; labelling 5 more." in capsys.readouterr().out
