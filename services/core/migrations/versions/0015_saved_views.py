"""Saved ways to look at the tasks of a project."""

from alembic import op

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
    CREATE TABLE work.saved_view (
      org_id     uuid        NOT NULL,
      id         uuid        NOT NULL DEFAULT uuidv7(),
      cell       smallint    NOT NULL DEFAULT 1,
      project_id uuid        NOT NULL,
      name       text        NOT NULL CHECK (length(name) BETWEEN 1 AND 60),
      -- Without it, only its maker sees it
      shared     boolean     NOT NULL,
      settings   jsonb       NOT NULL CHECK (jsonb_typeof(settings) = 'object'),
      created_by uuid        NOT NULL,
      version    integer     NOT NULL DEFAULT 1,
      created_at timestamptz NOT NULL DEFAULT now(),
      PRIMARY KEY (org_id, id),
      FOREIGN KEY (org_id, project_id) REFERENCES work.project (org_id, id)
    );
    CREATE UNIQUE INDEX shared_view_name
      ON work.saved_view (org_id, project_id, lower(name)) WHERE shared;
    CREATE UNIQUE INDEX own_view_name
      ON work.saved_view (org_id, project_id, created_by, lower(name)) WHERE NOT shared;
    ALTER TABLE work.saved_view ENABLE ROW LEVEL SECURITY;
    ALTER TABLE work.saved_view FORCE  ROW LEVEL SECURITY;
    CREATE POLICY org ON work.saved_view TO module_work
      USING      (org_id = current_setting('app.org_id')::uuid)
      WITH CHECK (org_id = current_setting('app.org_id')::uuid);
    -- For the clean-up of deleted projects, as migration 0013 has it
    GRANT SELECT (org_id, project_id), DELETE ON work.saved_view TO core_relay;
    CREATE POLICY expired ON work.saved_view TO core_relay USING (EXISTS (
      SELECT FROM work.project p
      WHERE p.org_id = saved_view.org_id AND p.id = saved_view.project_id));
    """)


def downgrade() -> None:
    raise NotImplementedError("Migrations only move forward; restore from backup instead")
