import hmac
import os
from typing import Annotated
from uuid import UUID

from fastapi import Depends, FastAPI, Header, HTTPException

from qa import db, queue
from qa.config import load_agents, prompt_sha
from qa.models import Finding, RunRequest


def require_api_key(x_api_key: Annotated[str | None, Header()] = None) -> None:
    if not x_api_key or not hmac.compare_digest(x_api_key, os.environ["QA_API_KEY"]):
        raise HTTPException(status_code=401, detail="invalid API key")


app = FastAPI(title="Sundew", dependencies=[Depends(require_api_key)])


@app.post("/runs", status_code=202)
def create_run(req: RunRequest) -> dict:
    version = load_agents().get(req.agent_version)
    if version is None:
        raise HTTPException(status_code=422, detail=f"unknown agent_version {req.agent_version}")
    with db.connect() as conn:
        run_id = db.create_run(conn, req, db.upsert_agent_version(conn, version, prompt_sha(version.prompt_file)))
    queue.send_run(run_id)  # after commit, so the worker always finds the row
    return {"run_id": str(run_id)}


def _run_or_404(conn, run_id: UUID) -> dict:
    run = db.get_run(conn, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="run not found")
    return run


@app.get("/runs/{run_id}")
def get_run(run_id: UUID) -> dict:
    with db.connect() as conn:
        run = _run_or_404(conn, run_id)
    return {k: run[k] for k in ("id", "agent_version", "status", "end_reason", "target_url", "viewport",
                                "steps_count", "tokens_in", "tokens_out", "cost_usd", "blocked_navigations",
                                "error", "worker_sha", "created_at", "started_at", "finished_at")}


@app.post("/runs/{run_id}/cancel")
def cancel_run(run_id: UUID) -> dict:
    with db.connect() as conn:
        _run_or_404(conn, run_id)
        return {"cancelled": db.cancel_run(conn, run_id)}


@app.get("/runs/{run_id}/findings")
def get_findings(run_id: UUID) -> list[Finding]:
    with db.connect() as conn:
        _run_or_404(conn, run_id)
        return db.get_findings(conn, run_id)
