"""What each connected model can do, found out by trying."""

from alembic import op

revision = "0049"
down_revision = "0048"
branch_labels = None
depends_on = None

FOUND = "text CHECK ({} IN ('yes', 'no', 'slow'))"


def upgrade() -> None:
    op.execute(f"""
    -- One row for each test: first it waits, then it holds what was found
    CREATE TABLE ai.probe (
      org_id        uuid        NOT NULL,
      id            uuid        NOT NULL,
      cell          smallint    NOT NULL DEFAULT 1,
      connection_id uuid        NOT NULL,
      why           text        NOT NULL CHECK (why IN ('added', 'nightly', 'asked')),
      next_try      timestamptz NOT NULL DEFAULT now(),
      tries         int         NOT NULL DEFAULT 0,
      -- A worker is at it, and says so again before this
      held_until    timestamptz,
      ended_at      timestamptz,
      -- Null while it waits, and when the model could not be asked
      level         text        CHECK (level IN ('not_enough', 'basic', 'full', 'pictures')),
      -- Why it could not be asked
      failed        text,
      -- What it can. Null: not tried, because what came before failed
      shape         {FOUND.format("shape")},
      memory        {FOUND.format("memory")},
      tools         {FOUND.format("tools")},
      long_memory   {FOUND.format("long_memory")},
      pictures      {FOUND.format("pictures")},
      -- The long text costs the most, so not every night has one
      long_at       timestamptz,
      tokens_read    int        NOT NULL DEFAULT 0,
      tokens_written int        NOT NULL DEFAULT 0,
      PRIMARY KEY (org_id, id),
      FOREIGN KEY (org_id, connection_id) REFERENCES ai.connection (org_id, id) ON DELETE CASCADE,
      CHECK ((ended_at IS NULL) = (level IS NULL AND failed IS NULL)),
      CHECK (level IS NULL OR failed IS NULL)
    );
    CREATE UNIQUE INDEX probe_waiting ON ai.probe (org_id, connection_id) WHERE ended_at IS NULL;
    CREATE INDEX probe_of_connection ON ai.probe (org_id, connection_id, id DESC);
    CREATE INDEX probe_next ON ai.probe (next_try) WHERE ended_at IS NULL;
    ALTER TABLE ai.probe ENABLE ROW LEVEL SECURITY;
    ALTER TABLE ai.probe FORCE  ROW LEVEL SECURITY;
    CREATE POLICY org ON ai.probe TO module_ai
      USING      (org_id = nullif(current_setting('app.org_id', true), '')::uuid)
      WITH CHECK (org_id = nullif(current_setting('app.org_id', true), '')::uuid);
    SELECT kit.erasable('ai.probe');

    -- The jobs find their work over all organizations, and then act within one
    GRANT SELECT (org_id, id, connection_id, next_try, tries, held_until, ended_at),
          UPDATE (next_try, tries, held_until), DELETE ON ai.probe TO core_relay;
    CREATE POLICY job ON ai.probe TO core_relay USING (true);
    """)


def downgrade() -> None:
    raise NotImplementedError("Migrations only move forward; restore from backup instead")
