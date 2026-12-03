import contextlib
import os
import signal
import sys
import threading
from decimal import Decimal
from urllib.parse import urlsplit
from uuid import UUID

from playwright.sync_api import sync_playwright

from qa import db, queue, storage
from qa.agent.browser import new_session
from qa.agent.loop import run_agent
from qa.agent.tools import FINDING_TOOLS
from qa.config import load_agents
from qa.models import EndReason, RunRequest, RunResult, StepRecord
from qa.proxy.main import proxy_credentials
from qa.worker import ecs_sandbox, sandbox
from qa.worker.sandbox import Sandbox

REAP_AFTER_S = 3900  # the max time cap plus headroom; startup closes runs older than this
VISIBILITY_S = 120
HEARTBEAT_S = 30
DEAD_AFTER_S = 3 * HEARTBEAT_S


@contextlib.contextmanager
def connect_remote(sb: Sandbox):
    with sync_playwright() as p:
        browser = p.chromium.connect(sb.ws_endpoint)
        try:
            yield browser
        finally:
            browser.close()


def _crash(error: Exception) -> RunResult:
    return RunResult(findings=[], end_reason=EndReason.crash, steps=0, tokens_in=0, tokens_out=0,
                     cost_usd=Decimal(0), duration_s=0.0, blocked_navigations=0, error=repr(error))


def _record(conn, run_id: UUID, result: RunResult, finding_steps: list[int] | None = None) -> None:
    conn.rollback()  # a failed step write may have aborted the transaction; steps already committed stay
    db.insert_findings(conn, run_id, result.findings, finding_steps)
    db.finish_run(conn, run_id, result)
    conn.commit()


def _driver() -> tuple:
    if os.environ.get("QA_SANDBOX", "docker") == "ecs":
        return ecs_sandbox.start_ecs_sandbox, ecs_sandbox.stop_ecs_sandbox, ecs_sandbox.reap_ecs_sandboxes
    return sandbox.start_sandbox, sandbox.stop_sandbox, sandbox.reap_sandboxes


def _egress_proxy(req: RunRequest) -> dict | None:
    server = os.environ.get("QA_EGRESS_PROXY")
    if not server or req.app_variant:
        return None
    url = urlsplit(str(req.target_url))
    username, password = proxy_credentials(os.environ["PROXY_SECRET"].encode(), url.hostname, url.port or (443 if url.scheme == "https" else 80))
    return {"server": server, "username": username, "password": password}


def _touch(run_id: UUID) -> None:
    with db.connect() as own_conn:  # psycopg connections are not shared across threads; a fresh one per beat self-heals
        db.touch_run(own_conn, run_id)


@contextlib.contextmanager
def _heartbeat(run_id: UUID, receipt: str | None, interval_s: float):
    done = threading.Event()

    def beat() -> None:
        while not done.wait(interval_s):
            for name, call in (("extend", lambda: receipt and queue.extend(receipt, VISIBILITY_S)),
                               ("touch", lambda: _touch(run_id))):
                try:  # each beat and each call is independent: a failure never disables the next one
                    call()
                except Exception as e:  # noqa: BLE001 - a missed beat must not kill the run
                    print(f"run {run_id}: heartbeat {name} failed: {e!r}", file=sys.stderr, flush=True)

    thread = threading.Thread(target=beat, daemon=True)
    thread.start()
    try:
        yield
    finally:
        done.set()
        thread.join()


def process_run(run_id: UUID, conn, client, start=None, stop=None, connect_browser=connect_remote,
                receipt: str | None = None, heartbeat_s: float = HEARTBEAT_S) -> None:
    default_start, default_stop, _ = _driver()
    start, stop = start or default_start, stop or default_stop
    if not db.claim_run(conn, run_id, os.environ.get("QA_GIT_SHA", "unknown")):
        db.close_dead_run(conn, run_id, DEAD_AFTER_S)  # redelivered: close it only if its worker stopped heartbeating
        conn.commit()
        return  # otherwise a duplicate delivery: someone else has (or had) this run
    conn.commit()
    finding_shots: list[str | None] = []
    finding_steps: list[int] = []

    def on_step(step: StepRecord) -> None:
        prefix = f"runs/{run_id}/steps/{step.idx}"
        shot = storage.put(f"{prefix}.png", step.screenshot_png, "image/png") if step.screenshot_png else None
        db.insert_step(conn, run_id, step, storage.put(f"{prefix}.txt", step.snapshot_text.encode(), "text/plain"), shot)
        conn.commit()
        for tool, result in zip(step.action["tools"], step.result["tool_results"], strict=True):
            if tool["name"] in FINDING_TOOLS and not result["is_error"]:
                finding_shots.append(shot)
                finding_steps.append(step.idx)

    with _heartbeat(run_id, receipt, heartbeat_s):
        sb = None
        try:
            req = RunRequest.model_validate(db.get_run(conn, run_id)["request"])
            version = load_agents()[req.agent_version]
            sb = start(run_id, urlsplit(str(req.target_url)).hostname, req.app_variant)
            with connect_browser(sb) as browser:
                session = new_session(browser, str(req.target_url), req.viewport, proxy=_egress_proxy(req),
                                      network_log=version.network_log)
                try:
                    result = run_agent(req, version, session, client, on_step=on_step)
                finally:
                    session.page.context.close()
            for finding, key in zip(result.findings, finding_shots, strict=False):
                finding.screenshot_key = key
        except (SystemExit, KeyboardInterrupt):
            _record(conn, run_id, _crash(RuntimeError("worker stopped mid-run")))
            raise  # the finally below still removes the sandbox
        except Exception as e:  # noqa: BLE001 - any failure is recorded as a crashed run
            result = _crash(e)
        finally:
            if sb is not None:
                try:
                    stop(sb)
                except Exception as e:  # noqa: BLE001 - the run's result must still be recorded
                    print(f"run {run_id}: sandbox stop failed: {e!r}", file=sys.stderr, flush=True)
    _record(conn, run_id, result, finding_steps)


def main() -> None:
    import anthropic

    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))  # docker stop: record the run and remove its sandbox
    client = anthropic.Anthropic()
    with db.connect() as conn:
        stale = db.fail_stale_runs(conn, REAP_AFTER_S)
    print(f"reaped {_driver()[2](REAP_AFTER_S)} stale sandboxes, closed {stale} stale runs", file=sys.stderr,
          flush=True)
    while True:
        for run_id, receipt in queue.receive():
            print(f"run {run_id}: start", file=sys.stderr, flush=True)
            with db.connect() as conn:
                process_run(run_id, conn, client, receipt=receipt)
            queue.delete(receipt)  # after recording: retries happen only if this process dies mid-run
            print(f"run {run_id}: done", file=sys.stderr, flush=True)


if __name__ == "__main__":
    main()
