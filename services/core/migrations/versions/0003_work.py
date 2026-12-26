"""Projects, members, workflow statuses and tasks."""

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

TABLES = ("project", "project_member", "workflow_status", "task")


def upgrade() -> None:
    op.execute("""
    CREATE SCHEMA work;
    GRANT USAGE ON SCHEMA work TO module_work;
    ALTER DEFAULT PRIVILEGES IN SCHEMA work
      GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO module_work;

    CREATE TABLE work.project (
      org_id           uuid        NOT NULL,
      id               uuid        NOT NULL DEFAULT uuidv7(),
      cell             smallint    NOT NULL DEFAULT 1,
      code             text        NOT NULL CHECK (code ~ '^[A-Z][A-Z0-9]{1,9}$'),
      name             text        NOT NULL CHECK (length(name) BETWEEN 1 AND 200),
      visibility       text        NOT NULL DEFAULT 'private'
                                   CHECK (visibility IN ('private', 'organization')),
      next_task_number integer     NOT NULL DEFAULT 1,
      version          bigint      NOT NULL DEFAULT 1,
      created_by       uuid        NOT NULL,
      created_at       timestamptz NOT NULL DEFAULT now(),
      deleted_at       timestamptz,
      PRIMARY KEY (org_id, id),
      UNIQUE (org_id, code)
    );

    CREATE TABLE work.project_member (
      org_id         uuid        NOT NULL,
      project_id     uuid        NOT NULL,
      cell           smallint    NOT NULL DEFAULT 1,
      principal_kind text        NOT NULL CHECK (principal_kind IN ('user', 'team')),
      principal_id   uuid        NOT NULL,
      role           text        NOT NULL
                     CHECK (role IN ('lead', 'manager', 'contributor', 'viewer', 'client')),
      created_at     timestamptz NOT NULL DEFAULT now(),
      PRIMARY KEY (org_id, project_id, principal_kind, principal_id),
      FOREIGN KEY (org_id, project_id) REFERENCES work.project (org_id, id),
      CHECK (role <> 'client' OR principal_kind = 'user')
    );

    CREATE TABLE work.workflow_status (
      org_id     uuid     NOT NULL,
      id         uuid     NOT NULL DEFAULT uuidv7(),
      cell       smallint NOT NULL DEFAULT 1,
      project_id uuid     NOT NULL,
      name       text     NOT NULL CHECK (length(name) BETWEEN 1 AND 60),
      category   text     NOT NULL
                 CHECK (category IN ('backlog', 'ready', 'active', 'done', 'cancelled')),
      position   smallint NOT NULL,
      PRIMARY KEY (org_id, id),
      UNIQUE (org_id, project_id, id),
      FOREIGN KEY (org_id, project_id) REFERENCES work.project (org_id, id)
    );

    CREATE TABLE work.task (
      org_id         uuid        NOT NULL,
      id             uuid        NOT NULL DEFAULT uuidv7(),
      cell           smallint    NOT NULL DEFAULT 1,
      project_id     uuid        NOT NULL,
      parent_id      uuid,
      number         integer     NOT NULL,
      title          text        NOT NULL CHECK (length(title) BETWEEN 1 AND 500),
      description    jsonb,
      status_id      uuid        NOT NULL,
      priority       smallint    NOT NULL DEFAULT 2 CHECK (priority BETWEEN 0 AND 3),
      owner_id       uuid,
      start_on       date,
      due_on         date,
      estimate_secs  integer     CHECK (estimate_secs >= 0),
      rank           text        COLLATE "C" NOT NULL,
      client_visible boolean     NOT NULL DEFAULT false,
      custom         jsonb       NOT NULL DEFAULT '{}',
      version        bigint      NOT NULL DEFAULT 1,
      created_by     uuid        NOT NULL,
      created_at     timestamptz NOT NULL DEFAULT now(),
      completed_at   timestamptz,
      deleted_at     timestamptz,
      PRIMARY KEY (org_id, id),
      UNIQUE (org_id, project_id, number),
      UNIQUE (org_id, project_id, id),
      FOREIGN KEY (org_id, project_id) REFERENCES work.project (org_id, id),
      FOREIGN KEY (org_id, project_id, parent_id) REFERENCES work.task (org_id, project_id, id),
      FOREIGN KEY (org_id, project_id, status_id)
        REFERENCES work.workflow_status (org_id, project_id, id),
      CONSTRAINT dates_in_order
        CHECK (due_on IS NULL OR start_on IS NULL OR due_on >= start_on)
    );
    CREATE INDEX task_order ON work.task (org_id, project_id, rank, id) WHERE deleted_at IS NULL;
    CREATE INDEX task_owner ON work.task (org_id, owner_id) WHERE deleted_at IS NULL;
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
