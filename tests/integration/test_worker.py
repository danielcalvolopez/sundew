import contextlib
from urllib.parse import urlsplit

import pytest

from qa import db
from qa.config import load_agents, prompt_sha
from qa.models import AppVariant, RunRequest
from qa.worker.main import process_run
from qa.worker.sandbox import Sandbox
from tests.fakes import FakeAnthropic, reply, tool

pytestmark = pytest.mark.db
V = load_agents()["v1-haiku"]
FINDING = {"title": "Broken", "category": "logic", "severity": "major", "flow": "f1", "expected": "x", "actual": "y",
           "url": "/", "repro_steps": ["open"], "evidence": "Fixture home"}


class FakeSandboxes:
    def __init__(self, fail=False):
        self.started, self.stopped, self.fail, self.variants = [], [], fail, []

    def start(self, run_id, target_host, app_variant):
        self.started.append(target_host)
        self.variants.append(app_variant)
        if self.fail:
            raise TimeoutError("sandbox did not start")
        return Sandbox(container=f"qa-sbx-{run_id}", network=f"qa-run-{run_id}", ws_endpoint="ws://unused",
                       target_host=target_host)

    def stop(self, sb):
        self.stopped.append(sb.container)


@pytest.fixture
def storage(monkeypatch, tmp_path):
    monkeypatch.delenv("S3_BUCKET", raising=False)
    monkeypatch.setenv("QA_LOCAL_STORAGE", str(tmp_path))
    return tmp_path


@pytest.fixture
def queued(site_url):
    with db.connect() as conn:
        req = RunRequest(target_url=site_url, flows=["Look around"], agent_version=V.name, authorised=True)
        return db.create_run(conn, req, db.upsert_agent_version(conn, V, prompt_sha(V.prompt_file)))


def run(run_id, client, sandboxes, browser):
    with db.connect() as conn:
        process_run(run_id, conn, client, start=sandboxes.start, stop=sandboxes.stop,
                    connect_browser=lambda sb: contextlib.nullcontext(browser))
    with db.connect() as conn:
        return db.get_run(conn, run_id), db.get_findings(conn, run_id)


def test_happy_path_persists_steps_and_findings(queued, browser, storage, site_url):
    sandboxes = FakeSandboxes()
    client = FakeAnthropic([reply(tool("report_finding", **FINDING)), reply(tool("finish", summary="d"))])
    row, findings = run(queued, client, sandboxes, browser)
    assert (row["status"], row["end_reason"], row["steps_count"]) == ("done", "finished", 2)
    assert [f.title for f in findings] == ["Broken"]
    assert findings[0].screenshot_key == f"runs/{queued}/steps/0.png"
    assert sandboxes.started == [urlsplit(site_url).hostname]
    assert sandboxes.stopped == [f"qa-sbx-{queued}"]
    with db.connect() as conn:
        steps = conn.execute("SELECT idx, snapshot_key, screenshot_key FROM steps WHERE run_id = %s ORDER BY idx",
                             (queued,)).fetchall()
    assert [s["idx"] for s in steps] == [0, 1]
    assert steps[0]["screenshot_key"] == f"runs/{queued}/steps/0.png"


def test_findings_record_the_step_that_reported_them(queued, browser, storage):
    client = FakeAnthropic([reply(tool("screenshot")), reply(tool("report_finding", **FINDING)),
                            reply(tool("screenshot")), reply(tool("report_finding", **FINDING | {"title": "Second"})),
                            reply(tool("finish", summary="d"))])
    run(queued, client, FakeSandboxes(), browser)
    with db.connect() as conn:
        rows = conn.execute("SELECT step_idx FROM findings WHERE run_id = %s ORDER BY idx", (queued,)).fetchall()
    assert [r["step_idx"] for r in rows] == [1, 3]


def test_step_snapshots_written_to_storage(queued, browser, storage):
    run(queued, FakeAnthropic([reply(tool("finish", summary="d"))]), FakeSandboxes(), browser)
    assert "TITLE: Index" in (storage / f"runs/{queued}/steps/0.txt").read_text()


def test_duplicate_delivery_skipped(queued, browser, storage):
    run(queued, FakeAnthropic([reply(tool("finish", summary="d"))]), FakeSandboxes(), browser)
    again = FakeSandboxes()
    run(queued, FakeAnthropic(), again, browser)
    assert again.started == []


def test_cancelled_run_is_not_claimed(queued, browser, storage):
    with db.connect() as conn:
        assert db.cancel_run(conn, queued)
        conn.commit()
    sandboxes = FakeSandboxes()
    run(queued, FakeAnthropic(), sandboxes, browser)
    with db.connect() as conn:
        assert db.get_run(conn, queued)["status"] == "cancelled"
    assert sandboxes.started == []


def test_agent_crash_marks_run_crash_and_stops_sandbox(queued, browser, storage, monkeypatch):
    from qa.worker import main

    monkeypatch.setattr(main, "run_agent", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("kaboom")))
    sandboxes = FakeSandboxes()
    row, _ = run(queued, FakeAnthropic(), sandboxes, browser)
    assert (row["status"], row["end_reason"]) == ("done", "crash")
    assert "kaboom" in row["error"]
    assert sandboxes.stopped == [f"qa-sbx-{queued}"]


def test_sandbox_start_failure_marks_crash(queued, browser, storage):
    row, _ = run(queued, FakeAnthropic(), FakeSandboxes(fail=True), browser)
    assert (row["status"], row["end_reason"]) == ("done", "crash")
    assert "sandbox did not start" in row["error"]


def test_stop_signal_mid_run_marks_crash_and_stops_sandbox(queued, browser, storage, monkeypatch):
    from qa.worker import main

    monkeypatch.setattr(main, "run_agent", lambda *a, **k: (_ for _ in ()).throw(SystemExit(0)))
    sandboxes = FakeSandboxes()
    with pytest.raises(SystemExit):
        run(queued, FakeAnthropic(), sandboxes, browser)
    with db.connect() as conn:
        row = db.get_run(conn, queued)
    assert (row["status"], row["end_reason"]) == ("done", "crash")
    assert "worker stopped" in row["error"]
    assert sandboxes.stopped == [f"qa-sbx-{queued}"]


def test_db_error_during_a_step_still_records_the_run(queued, browser, storage, monkeypatch):
    from qa.worker import main

    def broken_insert_step(conn, *args):
        conn.execute("SELECT 1/0")  # leaves the transaction aborted

    monkeypatch.setattr(main.db, "insert_step", broken_insert_step)
    row, _ = run(queued, FakeAnthropic([reply(tool("finish", summary="d"))]), FakeSandboxes(), browser)
    assert (row["status"], row["end_reason"]) == ("done", "crash")


def test_stale_running_runs_marked_crash(queued):
    with db.connect() as conn:
        db.claim_run(conn, queued, "sha")
        conn.execute("UPDATE runs SET started_at = now() - interval '2 hours' WHERE id = %s", (queued,))
    with db.connect() as conn:
        assert db.fail_stale_runs(conn, 3900) >= 1
        row = db.get_run(conn, queued)
    assert (row["status"], row["end_reason"]) == ("done", "crash")
    assert "worker died" in row["error"]


def test_redelivered_stale_run_is_closed_not_left_running(queued, browser, storage):
    with db.connect() as conn:
        db.claim_run(conn, queued, "sha")
        conn.execute("UPDATE runs SET heartbeat_at = now() - interval '5 minutes' WHERE id = %s", (queued,))
    row, _ = run(queued, FakeAnthropic(), FakeSandboxes(), browser)
    assert (row["status"], row["end_reason"]) == ("done", "crash")


def test_capped_run_is_recorded_as_its_cap_not_crash(queued, browser, storage, monkeypatch):
    from qa.models import EndReason, RunResult
    from qa.worker import main

    capped = RunResult(findings=[], end_reason=EndReason.cost_cap, steps=1, tokens_in=1, tokens_out=1,
                       cost_usd=0, duration_s=1.0, blocked_navigations=0, error=None)
    monkeypatch.setattr(main, "run_agent", lambda *a, **k: capped)
    row, _ = run(queued, FakeAnthropic(), FakeSandboxes(), browser)
    assert (row["status"], row["end_reason"], row["error"]) == ("done", "cost_cap", None)


def test_failing_stop_still_records_the_result(queued, browser, storage):
    sandboxes = FakeSandboxes()

    def bad_stop(sb):
        raise RuntimeError("stop denied")

    sandboxes.stop = bad_stop
    row, _ = run(queued, FakeAnthropic([reply(tool("finish", summary="d"))]), sandboxes, browser)
    assert (row["status"], row["end_reason"]) == ("done", "finished")


def test_worker_passes_the_variant_to_the_sandbox_driver(browser, storage, site_url):
    variant = AppVariant(app="shop", flag="t03")
    with db.connect() as conn:
        req = RunRequest(target_url=site_url, flows=["Look around"], agent_version=V.name, authorised=True,
                         app_variant=variant)
        run_id = db.create_run(conn, req, db.upsert_agent_version(conn, V, prompt_sha(V.prompt_file)))
    sandboxes = FakeSandboxes()
    run(run_id, FakeAnthropic([reply(tool("finish", summary="d"))]), sandboxes, browser)
    assert sandboxes.variants == [variant]


def _process_slow(queued, browser, monkeypatch, heartbeat_s=0.05, sleep_s=0.4, extend=None):
    import time

    from qa import queue
    from qa.worker import main

    extended = []
    monkeypatch.setattr(queue, "extend", extend or (lambda receipt, seconds: extended.append((receipt, seconds))))

    def slow_agent(*a, **kw):
        time.sleep(sleep_s)
        return main.RunResult(findings=[], end_reason=main.EndReason.finished, steps=0, tokens_in=0, tokens_out=0,
                              cost_usd=0, duration_s=0.0, blocked_navigations=0)

    monkeypatch.setattr(main, "run_agent", slow_agent)
    sandboxes = FakeSandboxes()
    with db.connect() as conn:
        main.process_run(queued, conn, FakeAnthropic(), start=sandboxes.start, stop=sandboxes.stop,
                         connect_browser=lambda sb: contextlib.nullcontext(browser), receipt="r1",
                         heartbeat_s=heartbeat_s)
    return extended


def test_heartbeat_extends_visibility_while_running(queued, browser, storage, monkeypatch):
    extended = _process_slow(queued, browser, monkeypatch)
    assert len(extended) >= 2
    assert set(extended) == {("r1", 120)}


def test_heartbeat_stops_when_the_run_ends(queued, browser, storage, monkeypatch):
    import time

    extended = _process_slow(queued, browser, monkeypatch)
    n = len(extended)
    time.sleep(0.3)
    assert len(extended) == n


def test_redelivered_run_with_a_stale_heartbeat_is_closed_as_crash(queued, browser, storage):
    with db.connect() as conn:
        db.claim_run(conn, queued, "sha")
        conn.execute("UPDATE runs SET heartbeat_at = now() - interval '5 minutes' WHERE id = %s", (queued,))
    row, _ = run(queued, FakeAnthropic(), FakeSandboxes(), browser)
    assert (row["status"], row["end_reason"]) == ("done", "crash")
    assert row["error"] == "worker stopped heartbeating"


def test_redelivered_run_with_a_fresh_heartbeat_is_left_running(queued, browser, storage):
    with db.connect() as conn:
        db.claim_run(conn, queued, "sha")
        db.touch_run(conn, queued)
    sandboxes = FakeSandboxes()
    row, _ = run(queued, FakeAnthropic(), sandboxes, browser)
    assert row["status"] == "running"
    assert sandboxes.started == []


def test_heartbeat_survives_a_transient_db_error(queued, browser, storage, monkeypatch):
    real, calls = db.touch_run, []

    def flaky(conn, run_id):
        calls.append(run_id)
        if len(calls) == 1:
            raise RuntimeError("db blip")
        real(conn, run_id)

    monkeypatch.setattr(db, "touch_run", flaky)
    _process_slow(queued, browser, monkeypatch)
    assert len(calls) >= 3


def test_heartbeat_still_touches_the_run_when_extend_fails(queued, browser, storage, monkeypatch):
    def boom(receipt, seconds):
        raise RuntimeError("invalid receipt handle")

    touched = []
    monkeypatch.setattr(db, "touch_run", lambda conn, run_id: touched.append(run_id))
    _process_slow(queued, browser, monkeypatch, extend=boom)
    assert len(touched) >= 2
