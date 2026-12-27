"""Templates, and the role a task was planned for."""

from alembic import op

revision = "0018"
down_revision = "0017"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
    CREATE TABLE work.template (
      org_id      uuid        NOT NULL,
      id          uuid        NOT NULL DEFAULT uuidv7(),
      cell        smallint    NOT NULL DEFAULT 1,
      name        text        NOT NULL CHECK (length(name) BETWEEN 1 AND 200),
      description text        NOT NULL DEFAULT '' CHECK (length(description) <= 5000),
      created_by  uuid        NOT NULL,
      created_at  timestamptz NOT NULL DEFAULT now(),
      version     integer     NOT NULL DEFAULT 1,
      PRIMARY KEY (org_id, id)
    );
    CREATE UNIQUE INDEX template_name ON work.template (org_id, lower(name));

    -- Never changed once saved. A better template is another version
    CREATE TABLE work.template_version (
      org_id      uuid        NOT NULL,
      id          uuid        NOT NULL DEFAULT uuidv7(),
      cell        smallint    NOT NULL DEFAULT 1,
      template_id uuid        NOT NULL,
      number      integer     NOT NULL CHECK (number > 0),
      -- What a list of templates says about it, without reading all of it
      summary     jsonb       NOT NULL,
      content     jsonb       NOT NULL,
      created_by  uuid        NOT NULL,
      created_at  timestamptz NOT NULL DEFAULT now(),
      PRIMARY KEY (org_id, id),
      UNIQUE (org_id, template_id, number),
      FOREIGN KEY (org_id, template_id) REFERENCES work.template (org_id, id) ON DELETE CASCADE
    );
    REVOKE UPDATE ON work.template_version FROM module_work;

    ALTER TABLE work.project
      ADD COLUMN template_version_id uuid,
      ADD CONSTRAINT project_template FOREIGN KEY (org_id, template_version_id)
        REFERENCES work.template_version (org_id, id) ON DELETE SET NULL (template_version_id);
    CREATE INDEX project_by_template ON work.project (org_id, template_version_id)
      WHERE template_version_id IS NOT NULL;

    -- Who the work is for, whoever ends up with it. Stays when nobody was chosen yet
    ALTER TABLE work.task
      ADD COLUMN role text CHECK (length(role) BETWEEN 1 AND 100);
    """)
    for table in ("template", "template_version"):
        op.execute(f"""
        ALTER TABLE work.{table} ENABLE ROW LEVEL SECURITY;
        ALTER TABLE work.{table} FORCE  ROW LEVEL SECURITY;
        CREATE POLICY org ON work.{table} TO module_work
          USING      (org_id = current_setting('app.org_id')::uuid)
          WITH CHECK (org_id = current_setting('app.org_id')::uuid);
        """)


def downgrade() -> None:
    raise NotImplementedError("Migrations only move forward; restore from backup instead")
