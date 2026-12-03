"""timeline data: the step that reported a finding, and each step's start offset

Revision ID: 0007
Revises: 0006
"""

from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE steps ADD COLUMN started_ms int")
    op.execute("ALTER TABLE findings ADD COLUMN step_idx int")


def downgrade() -> None:
    op.execute("ALTER TABLE findings DROP COLUMN step_idx")
    op.execute("ALTER TABLE steps DROP COLUMN started_ms")
