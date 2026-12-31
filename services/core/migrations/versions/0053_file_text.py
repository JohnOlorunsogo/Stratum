"""The text of files, for what works with it."""

from alembic import op

revision = "0053"
down_revision = "0052"
branch_labels = None
depends_on = None

OURS = "org_id = nullif(current_setting('app.org_id', true), '')::uuid"


def upgrade() -> None:
    op.execute(f"""
    -- Of a version, once something asked for it. It has the id of the version and goes with it
    CREATE TABLE file.reading (
      org_id   uuid        NOT NULL,
      id       uuid        NOT NULL,
      cell     smallint    NOT NULL DEFAULT 1,
      asked_at timestamptz NOT NULL DEFAULT now(),
      state    text        NOT NULL DEFAULT 'waiting'
                           CHECK (state IN ('waiting', 'read', 'no_text', 'not_text', 'locked',
                                            'broken', 'trouble')),
      ended_at timestamptz,
      -- In order. A page without text is empty
      pages    text[]      NOT NULL DEFAULT '{{}}',
      -- The document goes on after them
      more     boolean     NOT NULL DEFAULT false,
      -- For the job: when one may take it, and how often one did
      next_try timestamptz NOT NULL DEFAULT now(),
      tries    integer     NOT NULL DEFAULT 0,
      PRIMARY KEY (org_id, id),
      FOREIGN KEY (org_id, id) REFERENCES file.version (org_id, id) ON DELETE CASCADE,
      CHECK ((state = 'waiting') = (ended_at IS NULL)),
      CHECK ((state = 'read') = (cardinality(pages) > 0))
    );
    CREATE INDEX reading_waiting ON file.reading (next_try) WHERE state = 'waiting';
    ALTER TABLE file.reading ENABLE ROW LEVEL SECURITY;
    ALTER TABLE file.reading FORCE  ROW LEVEL SECURITY;
    CREATE POLICY org ON file.reading TO module_file USING ({OURS}) WITH CHECK ({OURS});
    SELECT kit.erasable('file.reading');

    -- The job finds its work over all organizations. It cannot read a text there
    GRANT SELECT (org_id, id, state, next_try, tries), UPDATE (next_try, tries)
      ON file.reading TO core_relay;
    CREATE POLICY job ON file.reading TO core_relay USING (true);
    """)


def downgrade() -> None:
    raise NotImplementedError("Migrations only move forward; restore from backup instead")
