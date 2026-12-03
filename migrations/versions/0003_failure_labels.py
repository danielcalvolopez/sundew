"""failure_labels: a proposed and a confirmed cause per miss or false alarm

Revision ID: 0003
Revises: 0002
"""

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

CAUSES = "('never_reached','saw_not_flagged','flagged_wrong','gave_up','misread_flow')"


def upgrade() -> None:
    op.execute(f"""
    DROP TABLE failure_labels;
    CREATE TABLE failure_labels (
        id serial PRIMARY KEY,
        case_id int NOT NULL REFERENCES cases ON DELETE CASCADE,
        finding_idx int,
        proposed_cause text NOT NULL CHECK (proposed_cause IN {CAUSES}),
        cause text NOT NULL CHECK (cause IN {CAUSES}),
        rationale text NOT NULL,
        labelled_by text NOT NULL CHECK (labelled_by IN ('model','human')),
        UNIQUE NULLS NOT DISTINCT (case_id, finding_idx)
    );
    """)


def downgrade() -> None:
    op.execute(f"""
    DO $$ BEGIN
        IF EXISTS (SELECT 1 FROM failure_labels) THEN
            RAISE EXCEPTION 'refusing to drop failure_labels: it holds labels, export them first';
        END IF;
    END $$;
    DROP TABLE failure_labels;
    CREATE TABLE failure_labels (
        case_id int NOT NULL REFERENCES cases ON DELETE CASCADE,
        cause text NOT NULL CHECK (cause IN {CAUSES}),
        labelled_by text NOT NULL,
        PRIMARY KEY (case_id, cause)
    );
    """)
