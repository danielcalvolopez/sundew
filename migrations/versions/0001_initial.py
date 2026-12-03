"""initial schema

Revision ID: 0001
Revises:
"""

from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

END_REASONS = "'finished','step_cap','time_cap','cost_cap','crash','loop_detected','refusal'"
CATEGORIES = "'logic','forms','state','navigation','layout','error_handling'"


def upgrade() -> None:
    op.execute(f"""
    CREATE TABLE agent_versions (
        id serial PRIMARY KEY,
        name text NOT NULL UNIQUE,
        strategy text NOT NULL CHECK (strategy IN ('A','B','C')),
        model text NOT NULL,
        prompt_sha text NOT NULL,
        config jsonb NOT NULL,
        created_at timestamptz NOT NULL DEFAULT now()
    );

    CREATE TABLE runs (
        id uuid PRIMARY KEY,
        agent_version_id int NOT NULL REFERENCES agent_versions,
        request jsonb NOT NULL,
        target_url text NOT NULL,
        flows jsonb NOT NULL,
        viewport text NOT NULL CHECK (viewport IN ('desktop','mobile')),
        limits jsonb NOT NULL,
        status text NOT NULL DEFAULT 'queued' CHECK (status IN ('queued','running','done')),
        end_reason text CHECK (end_reason IN ({END_REASONS})),
        steps_count int,
        tokens_in int,
        tokens_out int,
        cost_usd numeric(12,6),
        blocked_navigations int,
        error text,
        created_at timestamptz NOT NULL DEFAULT now(),
        started_at timestamptz,
        finished_at timestamptz
    );
    CREATE INDEX runs_status_idx ON runs (status);

    CREATE TABLE steps (
        run_id uuid NOT NULL REFERENCES runs ON DELETE CASCADE,
        idx int NOT NULL,
        snapshot_key text NOT NULL,
        snapshot_hash text NOT NULL,
        model_decision jsonb NOT NULL,
        action jsonb NOT NULL,
        result jsonb NOT NULL,
        tokens_in int NOT NULL,
        tokens_out int NOT NULL,
        cost_usd numeric(12,6) NOT NULL,
        duration_ms int NOT NULL,
        screenshot_key text,
        PRIMARY KEY (run_id, idx)
    );

    CREATE TABLE findings (
        id serial PRIMARY KEY,
        run_id uuid NOT NULL REFERENCES runs ON DELETE CASCADE,
        idx int NOT NULL,
        title text NOT NULL,
        category text NOT NULL CHECK (category IN ({CATEGORIES})),
        severity text NOT NULL CHECK (severity IN ('critical','major','minor')),
        flow text NOT NULL,
        expected text NOT NULL,
        actual text NOT NULL,
        url text NOT NULL,
        repro_steps jsonb NOT NULL,
        evidence text NOT NULL,
        screenshot_key text,
        confirmed boolean,
        UNIQUE (run_id, idx)
    );

    CREATE TABLE apps (
        id serial PRIMARY KEY,
        name text NOT NULL UNIQUE,
        repo_url text NOT NULL,
        commit_sha text NOT NULL
    );

    CREATE TABLE bugs (
        id serial PRIMARY KEY,
        app_id int NOT NULL REFERENCES apps,
        bug_id text NOT NULL,
        flag text NOT NULL,
        category text NOT NULL CHECK (category IN ({CATEGORIES})),
        difficulty text NOT NULL CHECK (difficulty IN ('main_path','deep')),
        location text NOT NULL,
        trigger text NOT NULL,
        symptom text NOT NULL,
        viewport text NOT NULL CHECK (viewport IN ('desktop','mobile')),
        reached_by text NOT NULL,
        split text NOT NULL CHECK (split IN ('dev','test')),
        kind text NOT NULL CHECK (kind IN ('planted','preexisting','injection')),
        UNIQUE (app_id, bug_id)
    );

    CREATE TABLE benchmark_runs (
        id serial PRIMARY KEY,
        agent_version_id int NOT NULL REFERENCES agent_versions,
        judge_model text NOT NULL,
        judge_prompt_sha text NOT NULL,
        split text NOT NULL,
        repeats int NOT NULL,
        header jsonb NOT NULL,
        created_at timestamptz NOT NULL DEFAULT now()
    );

    CREATE TABLE cases (
        id serial PRIMARY KEY,
        benchmark_run_id int NOT NULL REFERENCES benchmark_runs ON DELETE CASCADE,
        app_id int NOT NULL REFERENCES apps,
        bug_id int REFERENCES bugs,
        viewport text NOT NULL,
        repeat_idx int NOT NULL,
        run_id uuid REFERENCES runs,
        run_result jsonb NOT NULL
    );

    CREATE TABLE judgments (
        id serial PRIMARY KEY,
        case_id int NOT NULL UNIQUE REFERENCES cases ON DELETE CASCADE,
        bug_id int REFERENCES bugs,
        matched_finding_idx int,
        verdict text CHECK (verdict IN ('found','missed')),
        labels jsonb NOT NULL
    );

    CREATE TABLE false_alarms (
        case_id int NOT NULL REFERENCES cases ON DELETE CASCADE,
        finding_idx int NOT NULL,
        reason text NOT NULL,
        PRIMARY KEY (case_id, finding_idx)
    );

    CREATE TABLE failure_labels (
        case_id int NOT NULL REFERENCES cases ON DELETE CASCADE,
        cause text NOT NULL CHECK (cause IN ('never_reached','saw_not_flagged','flagged_wrong','gave_up','misread_flow')),
        labelled_by text NOT NULL,
        PRIMARY KEY (case_id, cause)
    );

    CREATE TABLE human_checks (
        judgment_id int PRIMARY KEY REFERENCES judgments ON DELETE CASCADE,
        human_verdict text NOT NULL,
        checked_at timestamptz NOT NULL DEFAULT now()
    );
    """)


def downgrade() -> None:
    op.execute("""
    DROP TABLE human_checks, failure_labels, false_alarms, judgments, cases, benchmark_runs, bugs, apps,
               findings, steps, runs, agent_versions;
    """)
