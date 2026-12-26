"""People who help with a task, labels, and subtasks."""

from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None

TABLES = ("task_contributor", "label", "task_label")


def upgrade() -> None:
    op.execute("""
    CREATE TABLE work.task_contributor (
      org_id     uuid     NOT NULL,
      cell       smallint NOT NULL DEFAULT 1,
      project_id uuid     NOT NULL,
      task_id    uuid     NOT NULL,
      user_id    uuid     NOT NULL,
      PRIMARY KEY (org_id, task_id, user_id),
      FOREIGN KEY (org_id, project_id, task_id)
        REFERENCES work.task (org_id, project_id, id) ON DELETE CASCADE
    );
    CREATE INDEX contributions_of_person ON work.task_contributor (org_id, user_id, task_id);

    -- A label belongs to one project, so a private project's labels stay private
    CREATE TABLE work.label (
      org_id     uuid        NOT NULL,
      id         uuid        NOT NULL DEFAULT uuidv7(),
      cell       smallint    NOT NULL DEFAULT 1,
      project_id uuid        NOT NULL,
      name       text        NOT NULL CHECK (length(name) BETWEEN 1 AND 50),
      created_at timestamptz NOT NULL DEFAULT now(),
      PRIMARY KEY (org_id, id),
      UNIQUE (org_id, project_id, id),
      FOREIGN KEY (org_id, project_id) REFERENCES work.project (org_id, id)
    );
    CREATE UNIQUE INDEX label_name ON work.label (org_id, project_id, lower(name));

    CREATE TABLE work.task_label (
      org_id     uuid     NOT NULL,
      cell       smallint NOT NULL DEFAULT 1,
      project_id uuid     NOT NULL,
      task_id    uuid     NOT NULL,
      label_id   uuid     NOT NULL,
      PRIMARY KEY (org_id, task_id, label_id),
      FOREIGN KEY (org_id, project_id, task_id)
        REFERENCES work.task (org_id, project_id, id) ON DELETE CASCADE,
      FOREIGN KEY (org_id, project_id, label_id)
        REFERENCES work.label (org_id, project_id, id) ON DELETE CASCADE
    );
    CREATE INDEX tasks_of_label ON work.task_label (org_id, project_id, label_id);

    CREATE INDEX children_of_task ON work.task (org_id, project_id, parent_id)
      WHERE parent_id IS NOT NULL;
    """)
    for table in TABLES:
        op.execute(f"""
        ALTER TABLE work.{table} ENABLE ROW LEVEL SECURITY;
        ALTER TABLE work.{table} FORCE  ROW LEVEL SECURITY;
        CREATE POLICY org ON work.{table}
          USING      (org_id = current_setting('app.org_id')::uuid)
          WITH CHECK (org_id = current_setting('app.org_id')::uuid);
        """)


def downgrade() -> None:
    raise NotImplementedError("Migrations only move forward; restore from backup instead")
