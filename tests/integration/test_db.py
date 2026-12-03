import contextlib
import uuid
from decimal import Decimal

import pytest

from qa import db
from qa.bench.judge import FindingLabel, Judgment
from qa.bench.runner import Case, CaseResult
from qa.config import load_agents, load_manifest, prompt_sha
from qa.models import EndReason, Finding, RunRequest, RunResult, StepRecord, Viewport

pytestmark = pytest.mark.db
V = load_agents()["v1-haiku"]
SHA = prompt_sha(V.prompt_file)
FINDING = Finding(title="t", category="logic", severity="minor", flow="f1", expected="e", actual="a", url="/u",
                  repro_steps=["s"], evidence="ev")


@pytest.fixture
def conn():
    c = db.connect()
    yield c
    c.rollback()
    c.close()


def req():
    return RunRequest(target_url="http://conduit:8080", flows=["f"], agent_version=V.name, authorised=True)


def result(**kw):
    base = {"findings": [FINDING], "end_reason": EndReason.finished, "steps": 3, "tokens_in": 10, "tokens_out": 5,
                "cost_usd": Decimal("0.012"), "duration_s": 2.5, "blocked_navigations": 1}
    return RunResult(**base | kw)


def new_run(conn):
    return db.create_run(conn, req(), db.upsert_agent_version(conn, V, SHA))


def test_claim_records_worker_sha(conn):
    run_id = new_run(conn)
    assert db.claim_run(conn, run_id, "abc")
    assert db.get_run(conn, run_id)["worker_sha"] == "abc"


def test_claim_run_once(conn):
    run_id = new_run(conn)
    assert db.claim_run(conn, run_id, "sha") is True
    assert db.claim_run(conn, run_id, "sha") is False
    assert db.claim_run(conn, uuid.uuid4(), "sha") is False


def test_get_run_returns_request(conn):
    run_id = new_run(conn)
    run = db.get_run(conn, run_id)
    assert run["status"] == "queued"
    assert RunRequest.model_validate(run["request"]) == req()
    assert db.get_run(conn, uuid.uuid4()) is None


def test_finish_run_records_totals(conn):
    run_id = new_run(conn)
    db.claim_run(conn, run_id, "sha")
    db.finish_run(conn, run_id, result())
    run = db.get_run(conn, run_id)
    assert (run["status"], run["end_reason"], run["steps_count"], run["blocked_navigations"]) == ("done", "finished", 3, 1)
    assert run["cost_usd"] == Decimal("0.012")


def test_findings_roundtrip(conn):
    run_id = new_run(conn)
    db.insert_findings(conn, run_id, [FINDING, FINDING.model_copy(update={"title": "second"})])
    assert [f.title for f in db.get_findings(conn, run_id)] == ["t", "second"]


def test_insert_step(conn):
    run_id = new_run(conn)
    step = StepRecord(idx=0, snapshot_hash="h", snapshot_text="t", decision={"a": 1}, action={}, result={},
                      tokens_in=1, tokens_out=1, cost_usd=Decimal("0.001"), duration_ms=5, started_ms=7)
    db.insert_step(conn, run_id, step, "runs/x/steps/0.txt", None)
    assert conn.execute("select count(*) from steps where run_id = %s", (run_id,)).fetchone()["count"] == 1


def test_insert_step_stores_started_ms(conn):
    run_id = new_run(conn)
    step = StepRecord(idx=0, snapshot_hash="h", snapshot_text="t", decision={}, action={}, result={},
                      tokens_in=1, tokens_out=1, cost_usd=Decimal(0), duration_ms=5, started_ms=1234)
    db.insert_step(conn, run_id, step, "k", None)
    assert conn.execute("select started_ms from steps where run_id = %s", (run_id,)).fetchone()["started_ms"] == 1234


def test_sync_manifest_idempotent(conn):
    m = load_manifest("conduit")
    app_id = db.sync_manifest(conn, m)
    assert db.sync_manifest(conn, m) == app_id
    assert conn.execute("select count(*) from bugs where app_id = %s", (app_id,)).fetchone()["count"] == len(m.bugs)


def test_save_benchmark_writes_cases_and_judgments(conn):
    m = load_manifest("conduit")
    db.sync_manifest(conn, m)
    bug = m.bugs[0]
    found = Judgment(planted_found=True, planted_finding_index=0,
                     findings=[FindingLabel(finding_index=0, label="planted", matched_bug_id=bug.id, rationale="r")])
    clean = Judgment(planted_found=None, planted_finding_index=None,
                     findings=[FindingLabel(finding_index=0, label="false_alarm", matched_bug_id=None, rationale="r")])
    results = [
        CaseResult(case=Case(app="conduit", bug=bug, viewport=Viewport.desktop, repeat=0), run=result(), judgment=found),
        CaseResult(case=Case(app="conduit", bug=None, viewport=Viewport.mobile, repeat=0), run=result(), judgment=clean),
    ]
    header = {"app": "conduit", "split": "dev", "repeats": 1, "agent": V.model_dump(), "prompt_sha": SHA,
              "judge_model": "claude-sonnet-5-5", "judge_prompt_sha": "def456def456"}
    bench_id = db.save_benchmark(conn, header, results, [None, None])
    rows = conn.execute("select verdict from judgments j join cases c on c.id = j.case_id where c.benchmark_run_id = %s"
                        " order by c.id", (bench_id,)).fetchall()
    assert [r["verdict"] for r in rows] == ["found", None]
    alarms = conn.execute("select count(*) from false_alarms fa join cases c on c.id = fa.case_id"
                          " where c.benchmark_run_id = %s", (bench_id,)).fetchone()["count"]
    assert alarms == 1


def test_rejudge_of_an_api_pass_writes_a_new_benchmark_run(conn, monkeypatch, tmp_path):
    from qa import cli
    from qa.bench import runner
    from tests.fakes import FakeAnthropic

    m = load_manifest("conduit")
    db.sync_manifest(conn, m)
    clean = Judgment(planted_found=None, planted_finding_index=None, findings=[])
    results = [CaseResult(case=Case(app="conduit", bug=None, viewport=Viewport.mobile, repeat=0), run=result(findings=[]),
                          judgment=clean)]
    head = {"app": "conduit", "split": "dev", "repeats": 1, "agent": V.model_dump(), "prompt_sha": SHA, "via": "api",
            "judge_model": "claude-sonnet-5-5", "judge_prompt_sha": "def456def456"}
    runner.save_results(results, head, tmp_path)
    src = next(tmp_path.glob("*.json"))
    monkeypatch.setattr(runner, "judge_case", lambda *a: clean)
    monkeypatch.setattr(cli, "make_client", lambda: FakeAnthropic())
    monkeypatch.setattr(cli, "OUT", tmp_path / "out")
    monkeypatch.setattr(db, "connect", lambda: contextlib.nullcontext(conn))
    assert cli.main(["bench", "rejudge", str(src)]) == 0
    row = conn.execute("select id, header from benchmark_runs order by id desc limit 1").fetchone()
    assert row["header"]["rejudged_from"] == str(src)
    assert row["header"]["judge_inputs_sha"] == runner.judge_inputs_sha(m, "dev")
    assert db.benchmark_header(conn, row["id"]) == row["header"]
    assert db.benchmark_header(conn, 0) is None


def test_agent_version_cannot_change_prompt_under_the_same_name(conn):
    v = V.model_copy(update={"name": f"test-{uuid.uuid4().hex[:8]}"})
    first = db.upsert_agent_version(conn, v, "aaaaaaaaaaaa")
    assert db.upsert_agent_version(conn, v, "aaaaaaaaaaaa") == first
    with pytest.raises(ValueError, match="new agent version name"):
        db.upsert_agent_version(conn, v, "bbbbbbbbbbbb")
    with pytest.raises(ValueError, match="new agent version name"):
        db.upsert_agent_version(conn, v.model_copy(update={"model": "claude-sonnet-5-5"}), "aaaaaaaaaaaa")


def test_wrong_label_reprompts_and_each_label_commits(conn, monkeypatch):
    from qa.bench.check import label_session, units

    m = load_manifest("conduit")
    db.sync_manifest(conn, m)
    bug = m.bugs[0]
    j = Judgment(planted_found=True, planted_finding_index=0, findings=[
        FindingLabel(finding_index=0, label="planted", matched_bug_id=bug.id, rationale="r"),
        FindingLabel(finding_index=1, label="preexisting", matched_bug_id=None, rationale="r")])
    case = CaseResult(case=Case(app="conduit", bug=bug, viewport=Viewport.desktop, repeat=0),
                      run=result(findings=[FINDING, FINDING]), judgment=j)
    header = {"app": "conduit", "split": "dev", "repeats": 1, "agent": V.model_dump(), "prompt_sha": SHA,
              "judge_model": "claude-sonnet-5-5", "judge_prompt_sha": "def456def456"}
    bench_id = db.save_benchmark(conn, header, [case], [None])
    commits = []
    monkeypatch.setattr(conn, "commit", lambda: commits.append(1))
    answers = iter(["", "bogus", "found", "false_alarm"])
    label_session(conn, units(db.judgment_rows(conn, [bench_id])), ask=lambda _: next(answers),
                  show=lambda *a: None)
    got = db.human_checks(conn, [bench_id])
    assert sorted((c["finding_idx"] is not None, c["human_label"]) for c in got) == [(False, "found"), (True, "false_alarm")]
    assert len(commits) == 2


def saved_bench_with_one_miss(conn):
    m = load_manifest("conduit")
    db.sync_manifest(conn, m)
    bug = m.bugs[0]
    j = Judgment(planted_found=False, planted_finding_index=None, findings=[])
    case = CaseResult(case=Case(app="conduit", bug=bug, viewport=Viewport.desktop, repeat=0),
                      run=result(findings=[]), judgment=j)
    header = {"app": "conduit", "split": "dev", "repeats": 1, "agent": V.model_dump(), "prompt_sha": SHA,
              "judge_model": "claude-sonnet-5-5", "judge_prompt_sha": "def456def456",
              "flows": {"f1": "do a thing"}}
    bench_id = db.save_benchmark(conn, header, [case], [None])
    case_id = conn.execute("select id from cases where benchmark_run_id = %s", (bench_id,)).fetchone()["id"]
    return bench_id, case_id


def test_confirm_overrides_and_rerun_skips_confirmed(conn, monkeypatch):
    from qa.bench.diagnose import confirm_session

    bench, case_id = saved_bench_with_one_miss(conn)
    assert db.benchmark_split(conn, bench) == "dev"
    [item] = db.failure_items(conn, bench)
    assert item["case_id"] == case_id and item["finding_idx"] is None and item["flows"] == {"f1": "do a thing"}
    db.insert_failure_label(conn, case_id, None, "gave_up", "ran out of steps")
    assert db.failure_items(conn, bench) == [] and db.taxonomy(conn, bench) == {}
    commits = []
    monkeypatch.setattr(conn, "commit", lambda: commits.append(1))
    answers = iter(["bogus", "never_reached"])
    confirm_session(conn, bench, ask=lambda _: next(answers), show=lambda *a: None)
    assert db.taxonomy(conn, bench) == {"never_reached": 1} and db.unconfirmed_labels(conn, bench) == []
    assert db.failure_items(conn, bench) == []
    assert len(commits) == 1


def test_false_alarm_is_an_item_and_steps_come_back_in_order(conn):
    bench, case_id = saved_bench_with_one_miss(conn)
    conn.execute("INSERT INTO false_alarms (case_id, finding_idx, reason) VALUES (%s, 0, 'r')", (case_id,))
    assert sorted(i["finding_idx"] is None for i in db.failure_items(conn, bench)) == [False, True]
    run_id = new_run(conn)
    for idx in (1, 0):
        step = StepRecord(idx=idx, snapshot_hash="h", snapshot_text="t", decision={"text": []}, action={}, result={},
                          tokens_in=1, tokens_out=1, cost_usd=Decimal(0), duration_ms=1, started_ms=0)
        db.insert_step(conn, run_id, step, "k", None)
    assert [s["idx"] for s in db.steps_for_run(conn, run_id)] == [0, 1]
