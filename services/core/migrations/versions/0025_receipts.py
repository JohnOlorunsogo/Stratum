"""A receipt with an expense."""

from alembic import op

revision = "0025"
down_revision = "0024"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
    -- A file of the file module
    ALTER TABLE time_budget.expense ADD COLUMN receipt_id uuid;
    CREATE UNIQUE INDEX expense_receipt ON time_budget.expense (org_id, receipt_id)
      WHERE receipt_id IS NOT NULL;
    """)


def downgrade() -> None:
    raise NotImplementedError("Migrations only move forward; restore from backup instead")
