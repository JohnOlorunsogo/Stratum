"""What clients were asked to approve, and what they said. A decision can never be altered."""

from alembic import op

revision = "0031"
down_revision = "0030"
branch_labels = None
depends_on = None

TABLES = ("approval", "approval_round")


def upgrade() -> None:
    op.execute("""
    CREATE TABLE collaboration.approval (
      org_id     uuid        NOT NULL,
      id         uuid        NOT NULL DEFAULT uuidv7(),
      cell       smallint    NOT NULL DEFAULT 1,
      -- Stays, also when the thing goes to another project: others are asked there
      project_id uuid        NOT NULL,
      -- A milestone is a task
      about      text        NOT NULL CHECK (about IN ('task', 'file')),
      about_id   uuid        NOT NULL,
      created_at timestamptz NOT NULL DEFAULT now(),
      PRIMARY KEY (org_id, id),
      UNIQUE (org_id, project_id, about, about_id)
    );

    CREATE TABLE collaboration.approval_round (
      org_id       uuid        NOT NULL,
      approval_id  uuid        NOT NULL,
      number       int         NOT NULL CHECK (number > 0),
      cell         smallint    NOT NULL DEFAULT 1,
      -- Exactly this one. Null for a milestone
      file_version int,
      -- As it was called and planned when they were asked
      title        text        NOT NULL,
      due_on       date,
      note         text        CHECK (length(note) BETWEEN 1 AND 2000),
      wanted_by    date,
      asked_by     uuid        NOT NULL,
      asked_at     timestamptz NOT NULL DEFAULT now(),
      state        text        NOT NULL DEFAULT 'asked'
                               CHECK (state IN ('asked', 'approved', 'changes_requested',
                                                'withdrawn')),
      decided_by   uuid,
      -- Their name then. A record must still say it when the account is gone
      decided_name text,
      decided_at   timestamptz,
      reason       text        CHECK (length(reason) BETWEEN 1 AND 2000),
      PRIMARY KEY (org_id, approval_id, number),
      FOREIGN KEY (org_id, approval_id) REFERENCES collaboration.approval (org_id, id)
        ON DELETE CASCADE,
      CHECK ((state = 'asked') = (decided_at IS NULL)),
      CHECK (state NOT IN ('approved', 'changes_requested')
             OR (decided_by IS NOT NULL AND decided_name IS NOT NULL)),
      CHECK (state <> 'changes_requested' OR reason IS NOT NULL)
    );
    CREATE UNIQUE INDEX approval_one_open_round
      ON collaboration.approval_round (org_id, approval_id) WHERE state = 'asked';

    -- The application can close a round once, and change nothing else of it
    REVOKE UPDATE, DELETE ON collaboration.approval_round FROM module_collaboration;
    GRANT UPDATE (state, decided_by, decided_name, decided_at, reason)
      ON collaboration.approval_round TO module_collaboration;
    REVOKE UPDATE ON collaboration.approval FROM module_collaboration;
    -- To lock it while a round is added or decided
    GRANT UPDATE (cell) ON collaboration.approval TO module_collaboration;
    CREATE FUNCTION collaboration.keep_decision() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      RAISE EXCEPTION 'a round that was decided cannot be changed';
    END $$;
    CREATE TRIGGER keep_decision BEFORE UPDATE ON collaboration.approval_round
      FOR EACH ROW WHEN (OLD.state <> 'asked') EXECUTE FUNCTION collaboration.keep_decision();

    ALTER TABLE collaboration.activity DROP CONSTRAINT activity_topic_check;
    ALTER TABLE collaboration.activity ADD CONSTRAINT activity_topic_check
      CHECK (topic IN ('tasks', 'comments', 'files', 'approvals', 'plan', 'project'));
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
