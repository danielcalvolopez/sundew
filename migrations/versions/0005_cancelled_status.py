"""runs.status allows 'cancelled': a run left queued when a pass stops

Revision ID: 0005
Revises: 0004
"""

from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE runs DROP CONSTRAINT runs_status_check")
    op.execute("ALTER TABLE runs ADD CONSTRAINT runs_status_check "
               "CHECK (status IN ('queued','running','done','cancelled'))")


def downgrade() -> None:
    op.execute("ALTER TABLE runs DROP CONSTRAINT runs_status_check")
    op.execute("ALTER TABLE runs ADD CONSTRAINT runs_status_check CHECK (status IN ('queued','running','done'))")
