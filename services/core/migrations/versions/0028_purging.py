"""The clean-up says what it removed for good, so other parts let go of it too."""

from alembic import op

revision = "0028"
down_revision = "0027"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
    GRANT INSERT ON events.outbox TO core_relay;
    CREATE INDEX notice_of_project ON notification.notice (org_id, project_id);
    """)


def downgrade() -> None:
    raise NotImplementedError("Migrations only move forward; restore from backup instead")
