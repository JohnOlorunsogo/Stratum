"""Dependencies, milestones, working calendars, time off and baselines."""

from alembic import op

revision = "0017"
down_revision = "0016"
branch_labels = None
depends_on = None

TABLES = ("dependency", "calendar", "holiday", "time_off", "baseline", "baseline_item")
# Go when their project does
OF_PROJECT = ("dependency", "baseline", "baseline_item")


def upgrade() -> None:
    op.execute("""
    ALTER TABLE work.task
      -- A point in time, on its due date
      ADD COLUMN milestone boolean NOT NULL DEFAULT false,
      -- Working days it takes its owner, from when its dates were last chosen. Null without dates,
      -- or when all of them were days off
      ADD COLUMN work_days integer CHECK (work_days > 0),
      ADD CONSTRAINT milestone_one_date CHECK (NOT milestone OR start_on IS NULL);

    CREATE TABLE work.dependency (
      org_id     uuid        NOT NULL,
      cell       smallint    NOT NULL DEFAULT 1,
      project_id uuid        NOT NULL,
      before_id  uuid        NOT NULL,
      after_id   uuid        NOT NULL,
      -- From which end of the first task to which end of the second
      kind       text        NOT NULL CHECK (kind IN ('FS', 'SS', 'FF', 'SF')),
      -- In working days. Less than zero is a lead
      lag_days   integer     NOT NULL DEFAULT 0 CHECK (lag_days BETWEEN -1000 AND 1000),
      created_by uuid        NOT NULL,
      created_at timestamptz NOT NULL DEFAULT now(),
      PRIMARY KEY (org_id, after_id, before_id),
      CHECK (before_id <> after_id),
      FOREIGN KEY (org_id, project_id, before_id)
        REFERENCES work.task (org_id, project_id, id) ON DELETE CASCADE,
      FOREIGN KEY (org_id, project_id, after_id)
        REFERENCES work.task (org_id, project_id, id) ON DELETE CASCADE
    );
    CREATE INDEX dependency_project ON work.dependency (org_id, project_id);
    CREATE INDEX dependency_before ON work.dependency (org_id, before_id);

    CREATE TABLE work.calendar (
      org_id     uuid        NOT NULL,
      id         uuid        NOT NULL DEFAULT uuidv7(),
      cell       smallint    NOT NULL DEFAULT 1,
      name       text        NOT NULL CHECK (length(name) BETWEEN 1 AND 100),
      -- Monday is 0
      weekdays   smallint[]  NOT NULL
                 CHECK (cardinality(weekdays) > 0 AND weekdays <@ '{0,1,2,3,4,5,6}'),
      is_default boolean     NOT NULL DEFAULT false,
      version    integer     NOT NULL DEFAULT 1,
      created_at timestamptz NOT NULL DEFAULT now(),
      PRIMARY KEY (org_id, id)
    );
    CREATE UNIQUE INDEX calendar_name ON work.calendar (org_id, lower(name));
    CREATE UNIQUE INDEX calendar_default ON work.calendar (org_id) WHERE is_default;

    CREATE TABLE work.holiday (
      org_id      uuid     NOT NULL,
      cell        smallint NOT NULL DEFAULT 1,
      calendar_id uuid     NOT NULL,
      day         date     NOT NULL,
      name        text     NOT NULL CHECK (length(name) BETWEEN 1 AND 200),
      PRIMARY KEY (org_id, calendar_id, day),
      FOREIGN KEY (org_id, calendar_id) REFERENCES work.calendar (org_id, id) ON DELETE CASCADE
    );

    ALTER TABLE work.project
      -- Without one, the organization's default
      ADD COLUMN calendar_id uuid,
      ADD CONSTRAINT project_calendar FOREIGN KEY (org_id, calendar_id)
        REFERENCES work.calendar (org_id, id) ON DELETE SET NULL (calendar_id),
      -- It starts when someone says so, and its first baseline is saved then
      ALTER COLUMN status SET DEFAULT 'planned';
    CREATE INDEX project_by_calendar ON work.project (org_id, calendar_id)
      WHERE calendar_id IS NOT NULL;

    -- Dates only. Why somebody is away is nobody's business here
    CREATE TABLE work.time_off (
      org_id     uuid        NOT NULL,
      id         uuid        NOT NULL DEFAULT uuidv7(),
      cell       smallint    NOT NULL DEFAULT 1,
      user_id    uuid        NOT NULL,
      first_on   date        NOT NULL,
      last_on    date        NOT NULL,
      created_by uuid        NOT NULL,
      created_at timestamptz NOT NULL DEFAULT now(),
      PRIMARY KEY (org_id, id),
      CHECK (last_on >= first_on AND last_on - first_on <= 366)
    );
    CREATE INDEX time_off_of_person ON work.time_off (org_id, user_id, first_on);

    CREATE TABLE work.baseline (
      org_id     uuid        NOT NULL,
      id         uuid        NOT NULL DEFAULT uuidv7(),
      cell       smallint    NOT NULL DEFAULT 1,
      project_id uuid        NOT NULL,
      created_by uuid,
      created_at timestamptz NOT NULL DEFAULT now(),
      PRIMARY KEY (org_id, id),
      UNIQUE (org_id, project_id, id),
      FOREIGN KEY (org_id, project_id) REFERENCES work.project (org_id, id)
    );
    CREATE TABLE work.baseline_item (
      org_id        uuid     NOT NULL,
      cell          smallint NOT NULL DEFAULT 1,
      project_id    uuid     NOT NULL,
      baseline_id   uuid     NOT NULL,
      -- A plain id: what was planned stays planned, whatever becomes of the task
      task_id       uuid     NOT NULL,
      start_on      date,
      due_on        date,
      estimate_secs integer,
      PRIMARY KEY (org_id, baseline_id, task_id),
      FOREIGN KEY (org_id, project_id, baseline_id)
        REFERENCES work.baseline (org_id, project_id, id) ON DELETE CASCADE
    );
    CREATE INDEX baseline_item_project ON work.baseline_item (org_id, project_id);

    ALTER TABLE work.bulk_change DROP CONSTRAINT bulk_change_kind_check,
      ADD CONSTRAINT bulk_change_kind_check
        CHECK (kind IN ('edit', 'move', 'copy', 'trash', 'plan'));
    """)
    for table in TABLES:
        op.execute(f"""
        ALTER TABLE work.{table} ENABLE ROW LEVEL SECURITY;
        ALTER TABLE work.{table} FORCE  ROW LEVEL SECURITY;
        CREATE POLICY org ON work.{table} TO module_work
          USING      (org_id = current_setting('app.org_id')::uuid)
          WITH CHECK (org_id = current_setting('app.org_id')::uuid);
        """)
    for table in OF_PROJECT:
        op.execute(f"""
        GRANT SELECT (org_id, project_id), DELETE ON work.{table} TO core_relay;
        CREATE POLICY expired ON work.{table} TO core_relay USING (EXISTS (
          SELECT FROM work.project p
          WHERE p.org_id = {table}.org_id AND p.id = {table}.project_id));
        """)


def downgrade() -> None:
    raise NotImplementedError("Migrations only move forward; restore from backup instead")
