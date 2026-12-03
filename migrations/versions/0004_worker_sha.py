"""worker_sha: the git sha of the worker image that claimed the run

Revision ID: 0004
Revises: 0003
"""

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE runs ADD COLUMN worker_sha text")


def downgrade() -> None:
    op.execute("ALTER TABLE runs DROP COLUMN worker_sha")
