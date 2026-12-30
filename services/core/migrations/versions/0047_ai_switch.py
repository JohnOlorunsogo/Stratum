"""The switch of each organization for AI, and the one stop for all of them."""

from alembic import op

revision = "0047"
down_revision = "0046"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
    -- Without a row: off
    CREATE TABLE ai.setting (
      org_id     uuid        PRIMARY KEY,
      cell       smallint    NOT NULL DEFAULT 1,
      version    bigint      NOT NULL DEFAULT 1,
      is_on      boolean     NOT NULL,
      changed_at timestamptz NOT NULL DEFAULT now()
    );
    ALTER TABLE ai.setting ENABLE ROW LEVEL SECURITY;
    ALTER TABLE ai.setting FORCE  ROW LEVEL SECURITY;
    CREATE POLICY org ON ai.setting TO module_ai
      USING      (org_id = nullif(current_setting('app.org_id', true), '')::uuid)
      WITH CHECK (org_id = nullif(current_setting('app.org_id', true), '')::uuid);
    SELECT kit.erasable('ai.setting');

    -- One row for the whole platform. Stopped at first, so nobody sees AI before operators say so.
    -- `let_in` are the organizations that may use it all the same
    CREATE TABLE ai.stop (
      one        boolean     PRIMARY KEY DEFAULT true CHECK (one),
      stopped    boolean     NOT NULL,
      let_in     uuid[]      NOT NULL DEFAULT '{}' CHECK (stopped OR let_in = '{}'),
      changed_at timestamptz NOT NULL DEFAULT now()
    );
    INSERT INTO ai.stop (stopped) VALUES (true);
    -- AI cannot open itself. Only the operator console can
    REVOKE INSERT, UPDATE, DELETE ON ai.stop FROM module_ai;
    GRANT USAGE ON SCHEMA ai TO core_operator;
    GRANT SELECT, UPDATE (stopped, let_in, changed_at) ON ai.stop TO core_operator;
    """)


def downgrade() -> None:
    raise NotImplementedError("Migrations only move forward; restore from backup instead")
