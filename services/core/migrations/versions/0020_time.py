"""Time entries, the running timer and timesheets."""

from alembic import op

revision = "0020"
down_revision = "0019"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
    CREATE SCHEMA time_budget;
    GRANT USAGE ON SCHEMA time_budget TO module_time_budget;
    ALTER DEFAULT PRIVILEGES IN SCHEMA time_budget
      GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO module_time_budget;

    -- What someone worked on one project in one week, as it goes to that project's approvers
    CREATE TABLE time_budget.timesheet (
      org_id       uuid        NOT NULL,
      id           uuid        NOT NULL DEFAULT uuidv7(),
      cell         smallint    NOT NULL DEFAULT 1,
      user_id      uuid        NOT NULL,
      project_id   uuid        NOT NULL,
      week_on      date        NOT NULL CHECK (extract(isodow FROM week_on) = 1),
      state        text        NOT NULL DEFAULT 'submitted'
                               CHECK (state IN ('submitted', 'approved', 'returned')),
      submitted_at timestamptz NOT NULL DEFAULT now(),
      decided_by   uuid,
      decided_at   timestamptz,
      reason       text        CHECK (length(reason) BETWEEN 1 AND 1000),
      version      bigint      NOT NULL DEFAULT 1,
      PRIMARY KEY (org_id, id),
      UNIQUE (org_id, user_id, project_id, id),
      CHECK ((state = 'submitted') = (decided_at IS NULL))
    );
    -- Late hours make a second one, but only once the first is approved
    CREATE UNIQUE INDEX timesheet_undecided
      ON time_budget.timesheet (org_id, user_id, project_id, week_on) WHERE state <> 'approved';
    CREATE INDEX timesheet_waiting ON time_budget.timesheet (org_id, project_id, week_on)
      WHERE state = 'submitted';

    CREATE TABLE time_budget.time_entry (
      org_id       uuid        NOT NULL,
      id           uuid        NOT NULL DEFAULT uuidv7(),
      cell         smallint    NOT NULL DEFAULT 1,
      user_id      uuid        NOT NULL,
      project_id   uuid        NOT NULL,
      task_id      uuid,
      worked_on    date        NOT NULL,
      -- Below zero only where a correction takes time away
      seconds      integer     NOT NULL CHECK (seconds BETWEEN -86400 AND 86400),
      billable     boolean     NOT NULL,
      note         text        CHECK (length(note) BETWEEN 1 AND 1000),
      state        text        NOT NULL DEFAULT 'open'
                               CHECK (state IN ('open', 'submitted', 'approved')),
      timesheet_id uuid,
      -- The approved entry this one puts right
      corrects_id  uuid,
      version      bigint      NOT NULL DEFAULT 1,
      created_by   uuid        NOT NULL,
      created_at   timestamptz NOT NULL DEFAULT now(),
      PRIMARY KEY (org_id, id),
      CHECK (seconds <> 0 AND (corrects_id IS NOT NULL OR seconds > 0)),
      CHECK ((state = 'open') = (timesheet_id IS NULL)),
      FOREIGN KEY (org_id, user_id, project_id, timesheet_id)
        REFERENCES time_budget.timesheet (org_id, user_id, project_id, id),
      FOREIGN KEY (org_id, corrects_id) REFERENCES time_budget.time_entry (org_id, id)
    );
    CREATE INDEX entry_by_person ON time_budget.time_entry (org_id, user_id, worked_on);
    CREATE INDEX entry_by_project ON time_budget.time_entry (org_id, project_id, worked_on, id);
    CREATE INDEX entry_by_task ON time_budget.time_entry (org_id, task_id)
      WHERE task_id IS NOT NULL;
    CREATE INDEX entry_by_sheet ON time_budget.time_entry (org_id, timesheet_id)
      WHERE timesheet_id IS NOT NULL;
    CREATE INDEX entry_corrections ON time_budget.time_entry (org_id, corrects_id)
      WHERE corrects_id IS NOT NULL;

    -- Approved time is what a client is billed for. No code path may change it, only add to it
    CREATE FUNCTION time_budget.keep_approved() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      IF OLD.state = 'approved' THEN
        RAISE EXCEPTION 'approved time is locked' USING ERRCODE = 'restrict_violation';
      END IF;
      RETURN CASE WHEN TG_OP = 'DELETE' THEN OLD ELSE NEW END;
    END $$;
    CREATE TRIGGER keep_approved BEFORE UPDATE OR DELETE ON time_budget.time_entry
      FOR EACH ROW EXECUTE FUNCTION time_budget.keep_approved();

    -- One for each person, over all their organizations
    CREATE TABLE time_budget.running_timer (
      user_id    uuid        PRIMARY KEY,
      org_id     uuid        NOT NULL,
      cell       smallint    NOT NULL DEFAULT 1,
      project_id uuid        NOT NULL,
      task_id    uuid,
      billable   boolean     NOT NULL,
      note       text        CHECK (length(note) BETWEEN 1 AND 1000),
      started_at timestamptz NOT NULL DEFAULT now(),
      -- The day it was where the person is
      started_on date        NOT NULL,
      version    bigint      NOT NULL DEFAULT 1
    );
    CREATE INDEX timer_by_org ON time_budget.running_timer (org_id, user_id);

    ALTER TABLE time_budget.timesheet     ENABLE ROW LEVEL SECURITY;
    ALTER TABLE time_budget.timesheet     FORCE  ROW LEVEL SECURITY;
    ALTER TABLE time_budget.time_entry    ENABLE ROW LEVEL SECURITY;
    ALTER TABLE time_budget.time_entry    FORCE  ROW LEVEL SECURITY;
    ALTER TABLE time_budget.running_timer ENABLE ROW LEVEL SECURITY;
    ALTER TABLE time_budget.running_timer FORCE  ROW LEVEL SECURITY;
    CREATE POLICY org ON time_budget.timesheet TO module_time_budget
      USING      (org_id = current_setting('app.org_id')::uuid)
      WITH CHECK (org_id = current_setting('app.org_id')::uuid);
    CREATE POLICY org ON time_budget.time_entry TO module_time_budget
      USING      (org_id = current_setting('app.org_id')::uuid)
      WITH CHECK (org_id = current_setting('app.org_id')::uuid);
    -- A person reaches their own wherever it runs, to stop it before starting another
    CREATE POLICY org ON time_budget.running_timer TO module_time_budget
      USING      (org_id = current_setting('app.org_id')::uuid
                  OR user_id = nullif(current_setting('app.user_id', true), '')::uuid)
      WITH CHECK (org_id = current_setting('app.org_id')::uuid);
    """)


def downgrade() -> None:
    raise NotImplementedError("Migrations only move forward; restore from backup instead")
