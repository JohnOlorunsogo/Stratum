"""Exports of all that an organization has."""

from alembic import op

revision = "0039"
down_revision = "0038"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
    CREATE TABLE platform.whole_export (
      org_id      uuid        NOT NULL,
      id          uuid        NOT NULL,
      cell        smallint    NOT NULL DEFAULT 1,
      asked_by    uuid        NOT NULL,
      asked_at    timestamptz NOT NULL DEFAULT now(),
      state       text        NOT NULL DEFAULT 'waiting'
                  CHECK (state IN ('waiting', 'making', 'ready', 'failed', 'gone')),
      tries       smallint    NOT NULL DEFAULT 0,
      -- Set again and again while it is being made. When that stops, another takes over
      alive_at    timestamptz,
      -- The upload that is under way
      handle      text,
      size        bigint,
      finished_at timestamptz,
      expires_at  timestamptz,
      PRIMARY KEY (org_id, id)
    );
    ALTER TABLE platform.whole_export ENABLE ROW LEVEL SECURITY;
    ALTER TABLE platform.whole_export FORCE  ROW LEVEL SECURITY;
    CREATE POLICY org ON platform.whole_export TO module_platform
      USING      (org_id = nullif(current_setting('app.org_id', true), '')::uuid)
      WITH CHECK (org_id = nullif(current_setting('app.org_id', true), '')::uuid);
    GRANT SELECT, INSERT, UPDATE ON platform.whole_export TO module_platform;
    -- One at a time
    CREATE UNIQUE INDEX one_whole_export ON platform.whole_export (org_id)
      WHERE state IN ('waiting', 'making');
    CREATE INDEX ON platform.whole_export (state, expires_at);
    GRANT SELECT (org_id, id, asked_at, state, tries, alive_at, expires_at)
      ON platform.whole_export TO core_relay;
    CREATE POLICY job ON platform.whole_export FOR SELECT TO core_relay USING (true);
    """)


def downgrade() -> None:
    raise NotImplementedError("Migrations only move forward; restore from backup instead")
