"""Notices between the team and its clients: what waits for the client, and what they decided."""

from alembic import op

revision = "0032"
down_revision = "0031"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
    ALTER TABLE notification.notice DROP CONSTRAINT notice_kind_check;
    ALTER TABLE notification.notice ADD CONSTRAINT notice_kind_check
      CHECK (kind IN ('assigned', 'mentioned', 'commented', 'approval', 'client', 'due', 'status',
                      'budget'));
    """)


def downgrade() -> None:
    raise NotImplementedError("Migrations only move forward; restore from backup instead")
