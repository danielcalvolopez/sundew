"""runs.heartbeat_at: the worker touches it while a run is in progress

Revision ID: 0006
Revises: 0005
"""

from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE runs ADD COLUMN heartbeat_at timestamptz")


def downgrade() -> None:
    op.execute("ALTER TABLE runs DROP COLUMN heartbeat_at")
