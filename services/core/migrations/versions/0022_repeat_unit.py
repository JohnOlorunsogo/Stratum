"""The job that makes repeating tasks may know which come by the month."""

from alembic import op

revision = "0022"
down_revision = "0021"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # A day of the month that is a day off can give way to an earlier one, so these are looked at
    # before their day
    op.execute("GRANT SELECT (unit) ON work.repeat TO core_relay")


def downgrade() -> None:
    raise NotImplementedError("Migrations only move forward; restore from backup instead")
