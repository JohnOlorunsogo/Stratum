"""Fields that a project adds to its tasks. The values stand with the task, by the field's id."""

from alembic import op

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
    CREATE TABLE work.custom_field (
      org_id     uuid        NOT NULL,
      id         uuid        NOT NULL DEFAULT uuidv7(),
      cell       smallint    NOT NULL DEFAULT 1,
      project_id uuid        NOT NULL,
      name       text        NOT NULL CHECK (length(name) BETWEEN 1 AND 60),
      kind       text        NOT NULL
        CHECK (kind IN ('text', 'number', 'money', 'date', 'person', 'choice', 'link')),
      currency   char(3)     CHECK ((currency IS NOT NULL) = (kind = 'money')),
      choices    jsonb       NOT NULL DEFAULT '[]' CHECK (jsonb_typeof(choices) = 'array'),
      version    integer     NOT NULL DEFAULT 1,
      created_at timestamptz NOT NULL DEFAULT now(),
      PRIMARY KEY (org_id, id),
      FOREIGN KEY (org_id, project_id) REFERENCES work.project (org_id, id)
    );
    CREATE UNIQUE INDEX custom_field_name
      ON work.custom_field (org_id, project_id, lower(name));
    ALTER TABLE work.custom_field ENABLE ROW LEVEL SECURITY;
    ALTER TABLE work.custom_field FORCE  ROW LEVEL SECURITY;
    CREATE POLICY org ON work.custom_field TO module_work
      USING      (org_id = current_setting('app.org_id')::uuid)
      WITH CHECK (org_id = current_setting('app.org_id')::uuid);

    -- For the clean-up of deleted projects, as migration 0013 has it
    GRANT SELECT (org_id, project_id), DELETE ON work.custom_field TO core_relay;
    CREATE POLICY expired ON work.custom_field TO core_relay USING (EXISTS (
      SELECT FROM work.project p
      WHERE p.org_id = custom_field.org_id AND p.id = custom_field.project_id));

    ALTER TABLE work.task ADD CONSTRAINT custom_is_object
      CHECK (jsonb_typeof(custom) = 'object');
    """)


def downgrade() -> None:
    raise NotImplementedError("Migrations only move forward; restore from backup instead")
