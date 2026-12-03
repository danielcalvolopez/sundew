"""human_checks keyed per verdict or per finding

Revision ID: 0002
Revises: 0001
"""

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
    DROP TABLE human_checks;
    CREATE TABLE human_checks (
        id serial PRIMARY KEY,
        judgment_id int NOT NULL REFERENCES judgments ON DELETE CASCADE,
        finding_idx int,
        judge_label text NOT NULL,
        human_label text NOT NULL,
        checked_at timestamptz NOT NULL DEFAULT now(),
        UNIQUE NULLS NOT DISTINCT (judgment_id, finding_idx)
    );
    """)


def downgrade() -> None:
    op.execute("""
    DO $$ BEGIN
        IF EXISTS (SELECT 1 FROM human_checks) THEN
            RAISE EXCEPTION 'refusing to drop human_checks: it holds labels, export them first';
        END IF;
    END $$;
    DROP TABLE human_checks;
    CREATE TABLE human_checks (
        judgment_id int PRIMARY KEY REFERENCES judgments ON DELETE CASCADE,
        human_verdict text NOT NULL,
        checked_at timestamptz NOT NULL DEFAULT now()
    );
    """)
