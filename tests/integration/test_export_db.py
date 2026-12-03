import pytest

from qa import db
from qa.config import load_agents, prompt_sha
from qa.models import Finding, RunRequest, StepRecord

pytestmark = pytest.mark.db
V = load_agents()["v1-haiku"]
FINDING = Finding(title="t", category="logic", severity="minor", flow="f1", expected="e", actual="a", url="/u",
                  repro_steps=["s"], evidence="ev")


@pytest.fixture
def conn():
    c = db.connect()
    yield c
    c.rollback()
    c.close()


def test_replay_steps_and_finding_steps_read_back(conn):
    run_id = db.create_run(conn, RunRequest(target_url="http://c:8080", flows=["f"], agent_version=V.name,
                                            authorised=True), db.upsert_agent_version(conn, V, prompt_sha(V.prompt_file)))
    for i in (1, 0, 2):
        db.insert_step(conn, run_id, StepRecord(idx=i, snapshot_hash="h", snapshot_text="t", decision={"d": i},
                                                action={"a": i}, result={"r": i}, tokens_in=1, tokens_out=1,
                                                cost_usd=0, duration_ms=7, started_ms=i * 10),
                       f"k/{i}.txt", f"k/{i}.png" if i else None)
    db.insert_findings(conn, run_id, [FINDING, FINDING], step_idxs=[2, 0])
    rows = db.replay_steps(conn, run_id)
    assert [r["idx"] for r in rows] == [0, 1, 2]
    assert rows[1] == {"idx": 1, "started_ms": 10, "duration_ms": 7, "model_decision": {"d": 1},
                       "action": {"a": 1}, "result": {"r": 1}, "screenshot_key": "k/1.png"}
    assert rows[0]["screenshot_key"] is None
    assert db.finding_steps(conn, run_id) == [2, 0]
