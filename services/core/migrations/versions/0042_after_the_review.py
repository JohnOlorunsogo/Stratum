"""What the security review of plans, single sign-on and the console asked for."""

from alembic import op

revision = "0042"
down_revision = "0041"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
    -- Stripe is asked with no transaction open. Questions are numbered, so that the answer to an
    -- older one never replaces that to a newer
    ALTER TABLE platform.subscription
      ADD COLUMN asked          bigint NOT NULL DEFAULT 0,
      ADD COLUMN answered       bigint NOT NULL DEFAULT 0,
      -- An order is under way, and another has to wait
      ADD COLUMN ordering_until timestamptz,
      -- It went wrong. The others come first
      ADD COLUMN try_after      timestamptz;
    GRANT SELECT (try_after) ON platform.subscription TO core_relay;
    ALTER TABLE identity.organization ADD COLUMN paid_answer bigint NOT NULL DEFAULT 0;

    -- When each person last came through the organization's system, and which keys they made then
    ALTER TABLE identity.sso_person ADD COLUMN seen_at timestamptz NOT NULL DEFAULT now();
    GRANT UPDATE (seen_at) ON identity.sso_person TO module_identity;
    ALTER TABLE identity.api_key ADD COLUMN through_sso boolean NOT NULL DEFAULT false;

    -- Operators see who owns an organization, and no other person. Accounts belong to no
    -- organization, so for the application itself nothing changes
    ALTER TABLE identity.user_account ENABLE ROW LEVEL SECURITY;
    CREATE POLICY application ON identity.user_account TO module_identity
      USING (true) WITH CHECK (true);
    DROP POLICY operator_reads ON identity.user_account;
    CREATE POLICY operator_reads ON identity.user_account FOR SELECT TO core_operator
      USING (EXISTS (SELECT FROM identity.membership m WHERE m.user_id = user_account.id
                     AND m.role = 'owner' AND m.ended_at IS NULL));
    """)


def downgrade() -> None:
    raise NotImplementedError("Migrations only move forward; restore from backup instead")
