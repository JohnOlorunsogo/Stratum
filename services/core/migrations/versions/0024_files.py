"""Files with their versions, what is on its way up, and what waits to be erased from storage."""

from alembic import op

revision = "0024"
down_revision = "0023"
branch_labels = None
depends_on = None

TABLES = ("file", "version", "upload", "doomed")


def upgrade() -> None:
    op.execute("""
    CREATE SCHEMA file;
    GRANT USAGE ON SCHEMA file TO module_file, core_relay;
    ALTER DEFAULT PRIVILEGES IN SCHEMA file
      GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO module_file;

    CREATE TABLE file.file (
      org_id     uuid        NOT NULL,
      id         uuid        NOT NULL,
      cell       smallint    NOT NULL DEFAULT 1,
      -- Where it is now. It follows its task when that moves
      project_id uuid        NOT NULL,
      -- The task it was added to, if any. All files of a project are one library
      task_id    uuid,
      -- A receipt belongs to an expense, and is not in the library
      purpose    text        NOT NULL CHECK (purpose IN ('library', 'receipt')),
      name       text        NOT NULL CHECK (length(name) BETWEEN 1 AND 255),
      created_by uuid        NOT NULL,
      created_at timestamptz NOT NULL DEFAULT now(),
      changed_at timestamptz NOT NULL DEFAULT now(),
      -- Of the record, not of what is in it
      version    bigint      NOT NULL DEFAULT 1,
      PRIMARY KEY (org_id, id)
    );
    CREATE INDEX file_library ON file.file (org_id, project_id, changed_at, id)
      WHERE purpose = 'library';
    CREATE INDEX file_of_task ON file.file (org_id, task_id) WHERE task_id IS NOT NULL;

    CREATE TABLE file.version (
      org_id      uuid        NOT NULL,
      id          uuid        NOT NULL,
      cell        smallint    NOT NULL DEFAULT 1,
      file_id     uuid        NOT NULL,
      number      integer     NOT NULL CHECK (number > 0),
      name        text        NOT NULL CHECK (length(name) BETWEEN 1 AND 255),
      size        bigint      NOT NULL CHECK (size > 0),
      -- What it is, told from what is in it and not from its name. Null until it was looked at
      kind        text,
      checksum    bytea       CHECK (length(checksum) = 32),
      -- Only one that is ready can be opened by anyone
      state       text        NOT NULL DEFAULT 'scanning'
                              CHECK (state IN ('scanning', 'ready', 'blocked')),
      blocked_for text        CHECK (blocked_for IN ('virus', 'program', 'too_complex', 'lost')),
      -- How far the check could look: all of it at once, in parts, or not behind a password
      checked     text        CHECK (checked IN ('whole', 'parts', 'locked')),
      preview     text        NOT NULL DEFAULT 'none'
                              CHECK (preview IN ('none', 'waiting', 'ready', 'failed')),
      -- Width and height of each picture
      pages       jsonb       NOT NULL DEFAULT '[]',
      uploaded_by uuid        NOT NULL,
      uploaded_at timestamptz NOT NULL DEFAULT now(),
      -- For the jobs: when one may take it, and how often one did
      next_try    timestamptz NOT NULL DEFAULT now(),
      tries       integer     NOT NULL DEFAULT 0,
      PRIMARY KEY (org_id, id),
      UNIQUE (org_id, file_id, number),
      FOREIGN KEY (org_id, file_id) REFERENCES file.file (org_id, id) ON DELETE CASCADE,
      CHECK ((state = 'blocked') = (blocked_for IS NOT NULL)),
      CHECK ((state = 'ready') <= (checked IS NOT NULL AND checksum IS NOT NULL)),
      CHECK (preview = 'none' OR state = 'ready')
    );
    CREATE INDEX version_to_scan ON file.version (next_try) WHERE state = 'scanning';
    CREATE INDEX version_to_draw ON file.version (next_try) WHERE preview = 'waiting';

    CREATE TABLE file.upload (
      org_id     uuid        NOT NULL,
      id         uuid        NOT NULL,
      cell       smallint    NOT NULL DEFAULT 1,
      project_id uuid        NOT NULL,
      task_id    uuid,
      purpose    text        NOT NULL,
      -- Set when it becomes a new version of a file
      file_id    uuid,
      name       text        NOT NULL,
      size       bigint      NOT NULL CHECK (size > 0),
      part_size  bigint      NOT NULL CHECK (part_size > 0),
      -- What the storage calls it
      handle     text        NOT NULL,
      created_by uuid        NOT NULL,
      created_at timestamptz NOT NULL DEFAULT now(),
      expires_at timestamptz NOT NULL,
      -- The file it became. Kept a while, so completing twice gives the same answer
      became     uuid,
      PRIMARY KEY (org_id, id)
    );
    CREATE INDEX upload_expired ON file.upload (expires_at);
    CREATE INDEX upload_of_person ON file.upload (org_id, created_by) WHERE became IS NULL;

    -- What is no longer anyone's, until the storage has erased it too
    CREATE TABLE file.doomed (
      org_id  uuid        NOT NULL,
      cell    smallint    NOT NULL DEFAULT 1,
      key     text        NOT NULL,
      -- An upload that was never completed
      handle  text,
      since   timestamptz NOT NULL DEFAULT now(),
      PRIMARY KEY (org_id, key)
    );
    CREATE INDEX doomed_since ON file.doomed (since);

    -- The jobs find their work over all organizations, and then act within one
    GRANT SELECT (org_id, id, state, preview, next_try, tries),
          UPDATE (next_try, tries) ON file.version TO core_relay;
    GRANT SELECT (org_id, id, expires_at) ON file.upload TO core_relay;
    GRANT SELECT, DELETE ON file.doomed TO core_relay;
    CREATE POLICY job ON file.version TO core_relay USING (true);
    CREATE POLICY job ON file.upload FOR SELECT TO core_relay USING (true);
    CREATE POLICY job ON file.doomed TO core_relay USING (true);
    """)
    for table in TABLES:
        op.execute(f"""
        ALTER TABLE file.{table} ENABLE ROW LEVEL SECURITY;
        ALTER TABLE file.{table} FORCE  ROW LEVEL SECURITY;
        CREATE POLICY org ON file.{table} TO module_file
          USING      (org_id = current_setting('app.org_id')::uuid)
          WITH CHECK (org_id = current_setting('app.org_id')::uuid);
        """)


def downgrade() -> None:
    raise NotImplementedError("Migrations only move forward; restore from backup instead")
