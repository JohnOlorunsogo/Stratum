"""How long an organization's plan lasts, and what was agreed with it apart from the plan."""

from alembic import op

revision = "0035"
down_revision = "0034"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
    ALTER TABLE identity.organization
      ADD CONSTRAINT organization_plan
        CHECK (plan IN ('trial', 'team', 'business', 'enterprise')),
      -- When it becomes read-only. Null: not at all
      ADD COLUMN ends_at timestamptz DEFAULT now() + interval '30 days',
      -- Limits by name that win over those of the plan
      ADD COLUMN agreed jsonb NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(agreed) = 'object'),
      -- How many days before the end we last wrote about it. Null: not yet
      ADD COLUMN end_told smallint;
    GRANT SELECT (id, plan, ends_at, end_told) ON identity.organization TO core_relay;
    """)


def downgrade() -> None:
    raise NotImplementedError("Migrations only move forward; restore from backup instead")
