"""Postgres access. Functions never commit: callers own the transaction (`with connect() as conn:` commits)."""

import os
import uuid
from uuid import UUID

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from qa.models import AgentVersion, Finding, Manifest, RunRequest, RunResult, StepRecord


def connect(dsn: str | None = None) -> psycopg.Connection:
    return psycopg.connect(dsn or os.environ["DATABASE_URL"], row_factory=dict_row)


def upsert_agent_version(conn, v: AgentVersion, prompt_sha: str) -> int:
    """Register an agent version, or return the existing one. A name is immutable: changing its prompt or config
    under the same name would silently re-point every earlier run and score at the new agent."""
    conn.execute(
        """INSERT INTO agent_versions (name, strategy, model, prompt_sha, config) VALUES (%s, %s, %s, %s, %s)
           ON CONFLICT (name) DO NOTHING""",
        (v.name, v.strategy, v.model, prompt_sha, Jsonb(v.model_dump(exclude_defaults=True))),
    )
    row = conn.execute("SELECT id, prompt_sha, config FROM agent_versions WHERE name = %s", (v.name,)).fetchone()
    if row["prompt_sha"] != prompt_sha or row["config"] != v.model_dump(exclude_defaults=True):
        raise ValueError(f"agent version {v.name} already exists with a different prompt or config; "
                         "use a new agent version name")
    return row["id"]


def create_run(conn, req: RunRequest, agent_version_id: int) -> UUID:
    run_id = uuid.uuid4()
    conn.execute(
        """INSERT INTO runs (id, agent_version_id, request, target_url, flows, viewport, limits)
           VALUES (%s, %s, %s, %s, %s, %s, %s)""",
        (run_id, agent_version_id, Jsonb(req.model_dump(mode="json")), str(req.target_url), Jsonb(req.flows),
         req.viewport.value, Jsonb(req.limits.model_dump(mode="json"))),
    )
    return run_id


def claim_run(conn, run_id: UUID, worker_sha: str) -> bool:
    row = conn.execute(
        """UPDATE runs SET status = 'running', started_at = now(), heartbeat_at = now(), worker_sha = %s
           WHERE id = %s AND status = 'queued' RETURNING id""",
        (worker_sha, run_id),
    ).fetchone()
    return row is not None


def cancel_run(conn, run_id: UUID) -> bool:
    row = conn.execute(
        "UPDATE runs SET status = 'cancelled', finished_at = now() WHERE id = %s AND status = 'queued' RETURNING id",
        (run_id,),
    ).fetchone()
    return row is not None


def fail_stale_runs(conn, max_age_s: int, run_id: UUID | None = None) -> int:
    """Mark runs still `running` after max_age_s as crashed: their worker died before recording a result."""
    rows = conn.execute(
        """UPDATE runs SET status = 'done', end_reason = 'crash', finished_at = now(),
               error = 'worker died before recording a result'
           WHERE status = 'running' AND started_at < now() - make_interval(secs => %s)
               AND (%s::uuid IS NULL OR id = %s::uuid)
           RETURNING id""",
        (max_age_s, run_id, run_id),
    ).fetchall()
    return len(rows)


def touch_run(conn, run_id: UUID) -> None:
    conn.execute("UPDATE runs SET heartbeat_at = now() WHERE id = %s AND status = 'running'", (run_id,))
    conn.commit()


def close_dead_run(conn, run_id: UUID, dead_after_s: int) -> bool:
    """Mark a `running` run as crashed if its worker stopped heartbeating; a live run is left alone."""
    row = conn.execute(
        """UPDATE runs SET status = 'done', end_reason = 'crash', finished_at = now(),
               error = 'worker stopped heartbeating'
           WHERE id = %s AND status = 'running'
               AND coalesce(heartbeat_at, started_at) < now() - make_interval(secs => %s)
           RETURNING id""",
        (run_id, dead_after_s),
    ).fetchone()
    return row is not None


def get_run(conn, run_id: UUID) -> dict | None:
    return conn.execute(
        """SELECT r.*, a.name AS agent_version FROM runs r JOIN agent_versions a ON a.id = r.agent_version_id
           WHERE r.id = %s""",
        (run_id,),
    ).fetchone()


def insert_step(conn, run_id: UUID, step: StepRecord, snapshot_key: str, screenshot_key: str | None) -> None:
    conn.execute(
        """INSERT INTO steps (run_id, idx, snapshot_key, snapshot_hash, model_decision, action, result, tokens_in,
               tokens_out, cost_usd, duration_ms, screenshot_key, started_ms)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
        (run_id, step.idx, snapshot_key, step.snapshot_hash, Jsonb(step.decision), Jsonb(step.action),
         Jsonb(step.result), step.tokens_in, step.tokens_out, step.cost_usd, step.duration_ms, screenshot_key,
         step.started_ms),
    )


def insert_findings(conn, run_id: UUID, findings: list[Finding], step_idxs: list[int | None] | None = None) -> None:
    for idx, f in enumerate(findings):
        step_idx = step_idxs[idx] if step_idxs and idx < len(step_idxs) else None
        conn.execute(
            """INSERT INTO findings (run_id, idx, title, category, severity, flow, expected, actual, url, repro_steps,
                   evidence, screenshot_key, confirmed, step_idx)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
            (run_id, idx, f.title, f.category.value, f.severity.value, f.flow, f.expected, f.actual, f.url,
             Jsonb(f.repro_steps), f.evidence, f.screenshot_key, f.confirmed, step_idx),
        )


def get_findings(conn, run_id: UUID) -> list[Finding]:
    rows = conn.execute("SELECT * FROM findings WHERE run_id = %s ORDER BY idx", (run_id,)).fetchall()
    return [Finding.model_validate(r) for r in rows]


def finish_run(conn, run_id: UUID, result: RunResult) -> None:
    conn.execute(
        """UPDATE runs SET status = 'done', finished_at = now(), end_reason = %s, steps_count = %s, tokens_in = %s,
               tokens_out = %s, cost_usd = %s, blocked_navigations = %s, error = %s
           WHERE id = %s""",
        (result.end_reason.value, result.steps, result.tokens_in, result.tokens_out, result.cost_usd,
         result.blocked_navigations, result.error, run_id),
    )


def sync_manifest(conn, m: Manifest) -> int:
    app_id = conn.execute(
        """INSERT INTO apps (name, repo_url, commit_sha) VALUES (%s, %s, %s)
           ON CONFLICT (name) DO UPDATE SET repo_url = excluded.repo_url, commit_sha = excluded.commit_sha
           RETURNING id""",
        (m.app, m.repo_url, m.commit_sha),
    ).fetchone()["id"]
    for b in m.bugs:
        conn.execute(
            """INSERT INTO bugs (app_id, bug_id, flag, category, difficulty, location, trigger, symptom, viewport,
                   reached_by, split, kind)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
               ON CONFLICT (app_id, bug_id) DO UPDATE SET flag = excluded.flag, category = excluded.category,
                   difficulty = excluded.difficulty, location = excluded.location, trigger = excluded.trigger,
                   symptom = excluded.symptom, viewport = excluded.viewport, reached_by = excluded.reached_by,
                   split = excluded.split, kind = excluded.kind""",
            (app_id, b.id, b.flag, b.category.value, b.difficulty, b.location, b.trigger, b.symptom,
             b.viewport.value, b.reached_by, b.split, b.kind),
        )
    return app_id


def save_benchmark(conn, header: dict, results: list, run_ids: list[UUID | None]) -> int:
    """Store one benchmark pass. `results` are CaseResults; the app's manifest must already be synced."""
    version = AgentVersion.model_validate(header["agent"])
    bench_id = conn.execute(
        """INSERT INTO benchmark_runs (agent_version_id, judge_model, judge_prompt_sha, split, repeats, header)
           VALUES (%s, %s, %s, %s, %s, %s) RETURNING id""",
        (upsert_agent_version(conn, version, header["prompt_sha"]), header["judge_model"],
         header["judge_prompt_sha"], header["split"], header["repeats"], Jsonb(header)),
    ).fetchone()["id"]
    app_id = conn.execute("SELECT id FROM apps WHERE name = %s", (header["app"],)).fetchone()["id"]
    bug_ids = {r["bug_id"]: r["id"] for r in conn.execute("SELECT id, bug_id FROM bugs WHERE app_id = %s", (app_id,))}
    for result, run_id in zip(results, run_ids, strict=True):
        bug_pk = bug_ids[result.case.bug.id] if result.case.bug else None
        case_id = conn.execute(
            """INSERT INTO cases (benchmark_run_id, app_id, bug_id, viewport, repeat_idx, run_id, run_result)
               VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id""",
            (bench_id, app_id, bug_pk, result.case.viewport.value, result.case.repeat, run_id,
             Jsonb(result.run.model_dump(mode="json"))),
        ).fetchone()["id"]
        j = result.judgment
        verdict = None if j.planted_found is None else ("found" if j.planted_found else "missed")
        conn.execute(
            "INSERT INTO judgments (case_id, bug_id, matched_finding_idx, verdict, labels) VALUES (%s, %s, %s, %s, %s)",
            (case_id, bug_pk, j.planted_finding_index, verdict, Jsonb([x.model_dump() for x in j.findings])),
        )
        for label in j.findings:
            if label.label == "false_alarm":
                conn.execute("INSERT INTO false_alarms (case_id, finding_idx, reason) VALUES (%s, %s, %s)",
                             (case_id, label.finding_index, label.rationale))
    return bench_id


def judgment_rows(conn, bench_ids: list[int]) -> list[dict]:
    return conn.execute(
        """SELECT j.id AS judgment_id, a.name AS app, b.bug_id, j.verdict, j.labels, c.run_result
           FROM judgments j JOIN cases c ON c.id = j.case_id JOIN apps a ON a.id = c.app_id
           LEFT JOIN bugs b ON b.id = j.bug_id
           WHERE c.benchmark_run_id = ANY(%s) ORDER BY j.id""",
        (bench_ids,),
    ).fetchall()


def benchmark_split(conn, bench_id: int) -> str | None:
    row = conn.execute("SELECT split FROM benchmark_runs WHERE id = %s", (bench_id,)).fetchone()
    return row["split"] if row else None


def benchmark_header(conn, bench_id: int) -> dict | None:
    row = conn.execute("SELECT header FROM benchmark_runs WHERE id = %s", (bench_id,)).fetchone()
    return row["header"] if row else None


def failure_items(conn, bench_id: int) -> list[dict]:
    """Misses and false alarms of one pass that have no failure label yet. finding_idx None means the missed bug."""
    rows = conn.execute(
        """SELECT c.id AS case_id, x.finding_idx, a.name AS app, b.bug_id, c.run_id, c.run_result, br.header
           FROM cases c
           JOIN benchmark_runs br ON br.id = c.benchmark_run_id
           JOIN apps a ON a.id = c.app_id
           LEFT JOIN bugs b ON b.id = c.bug_id
           JOIN (SELECT case_id, NULL::int AS finding_idx FROM judgments WHERE verdict = 'missed'
                 UNION ALL SELECT case_id, finding_idx FROM false_alarms) x ON x.case_id = c.id
           WHERE c.benchmark_run_id = %s
             AND NOT EXISTS (SELECT 1 FROM failure_labels f WHERE f.case_id = c.id
                             AND f.finding_idx IS NOT DISTINCT FROM x.finding_idx)
           ORDER BY c.id, x.finding_idx NULLS FIRST""",
        (bench_id,),
    ).fetchall()
    return [{k: v for k, v in r.items() if k != "header"} | {"flows": r["header"]["flows"]}
            for r in rows]


def steps_for_run(conn, run_id: UUID) -> list[dict]:
    return conn.execute(
        "SELECT idx, model_decision, action, result FROM steps WHERE run_id = %s ORDER BY idx", (run_id,)
    ).fetchall()


def replay_steps(conn, run_id: UUID) -> list[dict]:
    return conn.execute(
        """SELECT idx, started_ms, duration_ms, model_decision, action, result, screenshot_key
           FROM steps WHERE run_id = %s ORDER BY idx""", (run_id,)
    ).fetchall()


def finding_steps(conn, run_id: UUID) -> list[int | None]:
    rows = conn.execute("SELECT step_idx FROM findings WHERE run_id = %s ORDER BY idx", (run_id,)).fetchall()
    return [r["step_idx"] for r in rows]


def insert_failure_label(conn, case_id: int, finding_idx: int | None, cause: str, rationale: str) -> None:
    conn.execute(
        """INSERT INTO failure_labels (case_id, finding_idx, proposed_cause, cause, rationale, labelled_by)
           VALUES (%s, %s, %s, %s, %s, 'model')""",
        (case_id, finding_idx, cause, cause, rationale),
    )


def unconfirmed_labels(conn, bench_id: int) -> list[dict]:
    return conn.execute(
        """SELECT f.id AS label_id, f.case_id, f.finding_idx, f.proposed_cause, f.rationale, a.name AS app, b.bug_id,
               c.run_result
           FROM failure_labels f JOIN cases c ON c.id = f.case_id JOIN apps a ON a.id = c.app_id
           LEFT JOIN bugs b ON b.id = c.bug_id
           WHERE c.benchmark_run_id = %s AND f.labelled_by = 'model' ORDER BY f.id""",
        (bench_id,),
    ).fetchall()


def confirm_failure_label(conn, label_id: int, cause: str) -> None:
    conn.execute("UPDATE failure_labels SET cause = %s, labelled_by = 'human' WHERE id = %s", (cause, label_id))


def taxonomy(conn, bench_id: int) -> dict[str, int]:
    rows = conn.execute(
        """SELECT f.cause, count(*) AS n FROM failure_labels f JOIN cases c ON c.id = f.case_id
           WHERE c.benchmark_run_id = %s AND f.labelled_by = 'human' GROUP BY f.cause""",
        (bench_id,),
    ).fetchall()
    return {r["cause"]: r["n"] for r in rows}


def insert_human_check(conn, judgment_id: int, finding_idx: int | None, judge_label: str, human_label: str) -> None:
    conn.execute(
        "INSERT INTO human_checks (judgment_id, finding_idx, judge_label, human_label) VALUES (%s, %s, %s, %s)",
        (judgment_id, finding_idx, judge_label, human_label),
    )


def human_checks(conn, bench_ids: list[int]) -> list[dict]:
    return conn.execute(
        """SELECT h.judgment_id, h.finding_idx, h.judge_label, h.human_label
           FROM human_checks h JOIN judgments j ON j.id = h.judgment_id JOIN cases c ON c.id = j.case_id
           WHERE c.benchmark_run_id = ANY(%s) ORDER BY h.id""",
        (bench_ids,),
    ).fetchall()
