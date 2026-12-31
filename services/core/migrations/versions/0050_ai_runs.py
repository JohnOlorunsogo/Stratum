"""What people ask of AI: each request, what was said in it, and what all of it used."""

from alembic import op

revision = "0050"
down_revision = "0049"
branch_labels = None
depends_on = None

OURS = "org_id = nullif(current_setting('app.org_id', true), '')::uuid"


def upgrade() -> None:
    op.execute("""
    -- In tokens. There is always one, so nobody gets a bill they did not expect
    ALTER TABLE ai.setting ADD COLUMN monthly_limit bigint NOT NULL DEFAULT 5000000
      CHECK (monthly_limit >= 0);
    -- The one that does the work. Never changed by us: another may belong to another provider
    ALTER TABLE ai.connection ADD COLUMN used boolean NOT NULL DEFAULT false;
    CREATE UNIQUE INDEX connection_used ON ai.connection (org_id) WHERE used;
    GRANT UPDATE (used) ON ai.connection TO module_ai;

    CREATE TABLE ai.run (
      org_id         uuid        NOT NULL,
      id             uuid        NOT NULL,
      cell           smallint    NOT NULL DEFAULT 1,
      feature        text        NOT NULL,
      project_id     uuid        NOT NULL,
      -- Null some time after it ended: then only the counts are left
      asker_id       uuid,
      connection_id  uuid,
      asked_at       timestamptz NOT NULL DEFAULT now(),
      next_try       timestamptz NOT NULL DEFAULT now(),
      -- Whoever works on it writes only while this is still their number
      tries          int         NOT NULL DEFAULT 0,
      held_until     timestamptz,
      ended_at       timestamptz,
      how            text        CHECK (how IN ('done', 'failed', 'stopped')),
      why            text,
      lookups        int         NOT NULL DEFAULT 0,
      tokens_read    bigint      NOT NULL DEFAULT 0,
      tokens_written bigint      NOT NULL DEFAULT 0,
      PRIMARY KEY (org_id, id),
      CHECK ((ended_at IS NULL) = (how IS NULL)),
      CHECK ((how IS NOT DISTINCT FROM 'failed') = (why IS NOT NULL)),
      CHECK (ended_at IS NOT NULL OR asker_id IS NOT NULL)
    );
    -- Asking twice for the same is asking once
    CREATE UNIQUE INDEX run_open ON ai.run (org_id, asker_id, feature, project_id)
      WHERE ended_at IS NULL;
    CREATE INDEX run_next ON ai.run (next_try) WHERE ended_at IS NULL;
    CREATE INDEX run_old ON ai.run (ended_at) WHERE asker_id IS NOT NULL;

    -- What went to the model and what came back
    CREATE TABLE ai.step (
      org_id uuid        NOT NULL,
      run_id uuid        NOT NULL,
      n      int         NOT NULL,
      cell   smallint    NOT NULL DEFAULT 1,
      at     timestamptz NOT NULL DEFAULT now(),
      kind   text        NOT NULL CHECK (kind IN ('said', 'answered', 'looked_up', 'failed')),
      data   jsonb       NOT NULL,
      PRIMARY KEY (org_id, run_id, n),
      FOREIGN KEY (org_id, run_id) REFERENCES ai.run (org_id, id) ON DELETE CASCADE
    );

    -- Nobody is named here. A month is one of UTC
    CREATE TABLE ai.usage (
      org_id  uuid     NOT NULL,
      month   date     NOT NULL,
      feature text     NOT NULL,
      cell    smallint NOT NULL DEFAULT 1,
      calls   int      NOT NULL DEFAULT 0,
      read    bigint   NOT NULL DEFAULT 0,
      written bigint   NOT NULL DEFAULT 0,
      PRIMARY KEY (org_id, month, feature)
    );
    """)
    for table in ("run", "step", "usage"):
        op.execute(f"""
        ALTER TABLE ai.{table} ENABLE ROW LEVEL SECURITY;
        ALTER TABLE ai.{table} FORCE  ROW LEVEL SECURITY;
        CREATE POLICY org ON ai.{table} TO module_ai USING ({OURS}) WITH CHECK ({OURS});
        SELECT kit.erasable('ai.{table}');
        """)
    op.execute("""
    -- The jobs find their work over all organizations, and then act within one
    GRANT SELECT (org_id, id, next_try, tries, held_until, ended_at, asked_at, asker_id),
          UPDATE (tries, held_until, asker_id) ON ai.run TO core_relay;
    CREATE POLICY job ON ai.run TO core_relay USING (true);
    GRANT SELECT (org_id, run_id), DELETE ON ai.step TO core_relay;
    CREATE POLICY job ON ai.step TO core_relay USING (true);
    """)


def downgrade() -> None:
    raise NotImplementedError("Migrations only move forward; restore from backup instead")
