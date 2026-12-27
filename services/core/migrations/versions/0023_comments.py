"""Comments with their history, and what happened in a project."""

from alembic import op

revision = "0023"
down_revision = "0022"
branch_labels = None
depends_on = None

TABLES = ("comment", "comment_version", "activity")


def upgrade() -> None:
    op.execute("""
    CREATE SCHEMA collaboration;
    GRANT USAGE ON SCHEMA collaboration TO module_collaboration;
    ALTER DEFAULT PRIVILEGES IN SCHEMA collaboration
      GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO module_collaboration;

    CREATE TABLE collaboration.comment (
      org_id     uuid        NOT NULL,
      id         uuid        NOT NULL DEFAULT uuidv7(),
      cell       smallint    NOT NULL DEFAULT 1,
      -- Where its subject is now. It follows a task that moves
      project_id uuid        NOT NULL,
      about      text        NOT NULL CHECK (about IN ('project', 'task', 'file')),
      about_id   uuid        NOT NULL,
      -- The comment that began the thread. Null for that one
      reply_to   uuid,
      -- Who reads the thread. The database keeps replies from differing
      audience   text        NOT NULL CHECK (audience IN ('internal', 'client')),
      -- Null once deleted: the words go, a mark stays
      body       jsonb,
      author_id  uuid        NOT NULL,
      created_at timestamptz NOT NULL DEFAULT now(),
      edited_at  timestamptz,
      deleted_at timestamptz,
      version    bigint      NOT NULL DEFAULT 1,
      PRIMARY KEY (org_id, id),
      UNIQUE (org_id, id, audience),
      FOREIGN KEY (org_id, reply_to, audience)
        REFERENCES collaboration.comment (org_id, id, audience) ON DELETE CASCADE,
      CHECK ((body IS NULL) = (deleted_at IS NOT NULL))
    );
    CREATE INDEX comment_threads ON collaboration.comment (org_id, about, about_id, id)
      WHERE reply_to IS NULL;
    CREATE INDEX comment_replies ON collaboration.comment (org_id, reply_to, id)
      WHERE reply_to IS NOT NULL;
    CREATE INDEX comment_by_project ON collaboration.comment (org_id, project_id);

    -- What a comment said before each edit
    CREATE TABLE collaboration.comment_version (
      org_id     uuid        NOT NULL,
      comment_id uuid        NOT NULL,
      version    bigint      NOT NULL,
      cell       smallint    NOT NULL DEFAULT 1,
      body       jsonb       NOT NULL,
      written_at timestamptz NOT NULL,
      PRIMARY KEY (org_id, comment_id, version),
      FOREIGN KEY (org_id, comment_id) REFERENCES collaboration.comment (org_id, id)
        ON DELETE CASCADE
    );

    -- Built from events. Ids only: names are read when shown, with permission
    CREATE TABLE collaboration.activity (
      org_id     uuid        NOT NULL,
      event_id   uuid        NOT NULL,
      cell       smallint    NOT NULL DEFAULT 1,
      project_id uuid        NOT NULL,
      at         timestamptz NOT NULL,
      actor_id   uuid,
      topic      text        NOT NULL
                             CHECK (topic IN ('tasks', 'comments', 'files', 'plan', 'project')),
      kind       text        NOT NULL,
      about      text        NOT NULL CHECK (about IN ('project', 'task', 'file')),
      about_id   uuid        NOT NULL,
      changed    text[]      NOT NULL DEFAULT '{}',
      PRIMARY KEY (org_id, event_id)
    );
    CREATE INDEX activity_of_project ON collaboration.activity (org_id, project_id, at, event_id);
    CREATE INDEX activity_of_person
      ON collaboration.activity (org_id, project_id, actor_id, at, event_id);
    """)
    for table in TABLES:
        op.execute(f"""
        ALTER TABLE collaboration.{table} ENABLE ROW LEVEL SECURITY;
        ALTER TABLE collaboration.{table} FORCE  ROW LEVEL SECURITY;
        CREATE POLICY org ON collaboration.{table} TO module_collaboration
          USING      (org_id = current_setting('app.org_id')::uuid)
          WITH CHECK (org_id = current_setting('app.org_id')::uuid);
        """)


def downgrade() -> None:
    raise NotImplementedError("Migrations only move forward; restore from backup instead")
