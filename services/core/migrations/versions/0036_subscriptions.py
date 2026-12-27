"""What an organization pays for, as Stripe says it. No card, no address: those stay with Stripe."""

from alembic import op

revision = "0036"
down_revision = "0035"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
    CREATE TABLE platform.subscription (
      org_id        uuid        PRIMARY KEY,
      cell          smallint    NOT NULL DEFAULT 1,
      -- What Stripe calls the customer, the subscription and its one line
      customer      text        NOT NULL UNIQUE,
      reference     text        UNIQUE,
      item          text,
      -- The payment page that was opened last. Closed before another opens, so nobody pays twice
      page          text,
      status        text,
      plan          text        CHECK (plan IN ('team', 'business')),
      every         text        CHECK (every IN ('month', 'year')),
      by_invoice    boolean     NOT NULL DEFAULT false,
      people        integer,
      renews_at     timestamptz,
      ends_at       timestamptz,
      failing_since timestamptz,
      -- Someone came or left, and Stripe does not know yet
      people_due    boolean     NOT NULL DEFAULT false,
      looked_at     timestamptz NOT NULL DEFAULT now()
    );
    ALTER TABLE platform.subscription ENABLE ROW LEVEL SECURITY;
    ALTER TABLE platform.subscription FORCE  ROW LEVEL SECURITY;
    CREATE POLICY org ON platform.subscription TO module_platform
      USING      (org_id = nullif(current_setting('app.org_id', true), '')::uuid)
      WITH CHECK (org_id = nullif(current_setting('app.org_id', true), '')::uuid);
    GRANT SELECT, INSERT, UPDATE ON platform.subscription TO module_platform;
    CREATE INDEX ON platform.subscription (looked_at);
    -- The jobs find their work over all organizations, and then act within one
    GRANT SELECT (org_id, reference, people_due, looked_at) ON platform.subscription TO core_relay;
    CREATE POLICY job ON platform.subscription FOR SELECT TO core_relay USING (true);
    """)


def downgrade() -> None:
    raise NotImplementedError("Migrations only move forward; restore from backup instead")
