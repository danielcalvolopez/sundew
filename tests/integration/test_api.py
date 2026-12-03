import uuid

import pytest
from fastapi.testclient import TestClient

from qa import db, queue
from qa.api.app import app

pytestmark = pytest.mark.db
KEY = {"X-API-Key": "test-key"}
BODY = {"target_url": "http://conduit:8080", "flows": ["Log in"], "agent_version": "v1-haiku", "authorised": True}


@pytest.fixture
def sent(monkeypatch):
    """Capture queued run ids: a live worker may be consuming the real queue, so don't race it here.
    The real SQS round trip is exercised by the full-path benchmark (sundew bench run --via api)."""
    ids: list[uuid.UUID] = []
    monkeypatch.setattr(queue, "send_run", ids.append)
    return ids


@pytest.fixture
def client(monkeypatch, sent):
    monkeypatch.setenv("QA_API_KEY", "test-key")
    return TestClient(app)


def test_missing_api_key_401(client):
    assert client.post("/runs", json=BODY).status_code == 401


def test_wrong_api_key_401(client):
    assert client.get(f"/runs/{uuid.uuid4()}", headers={"X-API-Key": "nope"}).status_code == 401


def test_authorised_false_422(client):
    assert client.post("/runs", json=BODY | {"authorised": False}, headers=KEY).status_code == 422


def test_javascript_url_422(client):
    assert client.post("/runs", json=BODY | {"target_url": "javascript:alert(1)"}, headers=KEY).status_code == 422


def test_unknown_agent_version_422(client, sent):
    assert client.post("/runs", json=BODY | {"agent_version": "v9"}, headers=KEY).status_code == 422
    assert sent == []


def test_create_run_queues_message(client, sent):
    r = client.post("/runs", json=BODY, headers=KEY)
    assert r.status_code == 202
    run_id = uuid.UUID(r.json()["run_id"])
    run = client.get(f"/runs/{run_id}", headers=KEY).json()
    assert run["status"] == "queued" and run["agent_version"] == "v1-haiku"
    assert client.get(f"/runs/{run_id}/findings", headers=KEY).json() == []
    assert sent == [run_id]


def test_get_run_returns_worker_sha(client):
    run_id = client.post("/runs", json=BODY, headers=KEY).json()["run_id"]
    assert client.get(f"/runs/{run_id}", headers=KEY).json()["worker_sha"] is None
    with db.connect() as conn:
        assert db.claim_run(conn, uuid.UUID(run_id), "abc")
        conn.commit()
    assert client.get(f"/runs/{run_id}", headers=KEY).json()["worker_sha"] == "abc"


def test_get_unknown_run_404(client):
    assert client.get(f"/runs/{uuid.uuid4()}", headers=KEY).status_code == 404
    assert client.get(f"/runs/{uuid.uuid4()}/findings", headers=KEY).status_code == 404


def test_cancel_only_touches_queued_runs(client):
    queued_id = client.post("/runs", json=BODY, headers=KEY).json()["run_id"]
    running_id = client.post("/runs", json=BODY, headers=KEY).json()["run_id"]
    with db.connect() as conn:
        assert db.claim_run(conn, uuid.UUID(running_id), "abc")
        conn.commit()
    assert client.post(f"/runs/{running_id}/cancel", headers=KEY).json() == {"cancelled": False}
    assert client.get(f"/runs/{running_id}", headers=KEY).json()["status"] == "running"
    assert client.post(f"/runs/{queued_id}/cancel", headers=KEY).json() == {"cancelled": True}
    run = client.get(f"/runs/{queued_id}", headers=KEY).json()
    assert run["status"] == "cancelled" and run["finished_at"] is not None
    assert client.post(f"/runs/{uuid.uuid4()}/cancel", headers=KEY).status_code == 404
