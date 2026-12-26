"""What each change to many tasks did, kept for a day so that it can be undone."""

from alembic import op

revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
    CREATE TABLE work.bulk_change (
      org_id        uuid        NOT NULL,
      id            uuid        NOT NULL DEFAULT uuidv7(),
      cell          smallint    NOT NULL DEFAULT 1,
      -- Plain ids: this is gone long before a deleted project is
      project_id    uuid        NOT NULL,
      to_project_id uuid,
      kind          text        NOT NULL CHECK (kind IN ('edit', 'move', 'copy', 'trash')),
      actor_id      uuid        NOT NULL,
      at            timestamptz NOT NULL DEFAULT now(),
      undone_at     timestamptz,
      tasks         integer     NOT NULL,
      -- What to put back for each task, and what it must still be for that
      steps         jsonb       NOT NULL CHECK (jsonb_typeof(steps) = 'array'),
      PRIMARY KEY (org_id, id)
    );
    CREATE INDEX bulk_change_mine ON work.bulk_change (org_id, actor_id, at DESC);
    CREATE INDEX bulk_change_old ON work.bulk_change (at);
    ALTER TABLE work.bulk_change ENABLE ROW LEVEL SECURITY;
    ALTER TABLE work.bulk_change FORCE  ROW LEVEL SECURITY;
    CREATE POLICY org ON work.bulk_change TO module_work
      USING      (org_id = current_setting('app.org_id')::uuid)
      WITH CHECK (org_id = current_setting('app.org_id')::uuid);
    GRANT SELECT (org_id, at), DELETE ON work.bulk_change TO core_relay;
    CREATE POLICY expired ON work.bulk_change TO core_relay
      USING (at < now() - interval '24 hours');
    """)


def downgrade() -> None:
    raise NotImplementedError("Migrations only move forward; restore from backup instead")
