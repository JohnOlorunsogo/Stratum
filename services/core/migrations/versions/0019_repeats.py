"""Tasks that repeat."""

from alembic import op

revision = "0019"
down_revision = "0018"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
    -- Tasks that come again and again: each is a task of its own, and names its series
    CREATE TABLE work.repeat (
      org_id     uuid        NOT NULL,
      id         uuid        NOT NULL DEFAULT uuidv7(),
      cell       smallint    NOT NULL DEFAULT 1,
      project_id uuid        NOT NULL,
      unit       text        NOT NULL CHECK (unit IN ('day', 'week', 'month')),
      every      integer     NOT NULL CHECK (every BETWEEN 1 AND 99),
      -- For weeks only. Monday is 0
      weekdays   smallint[]  NOT NULL DEFAULT '{}' CHECK (weekdays <@ '{0,1,2,3,4,5,6}'),
      until      date,
      -- Weeks and months are counted from here
      starts_on  date        NOT NULL,
      -- The newest one and the next, by the rule: before days off are looked at. No next one
      -- once it has ended
      last_on    date        NOT NULL,
      next_on    date,
      created_by uuid        NOT NULL,
      created_at timestamptz NOT NULL DEFAULT now(),
      PRIMARY KEY (org_id, id),
      UNIQUE (org_id, project_id, id),
      CHECK ((unit = 'week') = (cardinality(weekdays) > 0)),
      FOREIGN KEY (org_id, project_id) REFERENCES work.project (org_id, id)
    );
    CREATE INDEX repeat_due ON work.repeat (next_on) WHERE next_on IS NOT NULL;
    ALTER TABLE work.repeat ENABLE ROW LEVEL SECURITY;
    ALTER TABLE work.repeat FORCE  ROW LEVEL SECURITY;
    CREATE POLICY org ON work.repeat TO module_work
      USING      (org_id = current_setting('app.org_id')::uuid)
      WITH CHECK (org_id = current_setting('app.org_id')::uuid);

    -- The job has to find what is due in every organization, and learns nothing else about it
    GRANT SELECT (org_id, id, project_id, next_on), DELETE ON work.repeat TO core_relay;
    CREATE POLICY due ON work.repeat FOR SELECT TO core_relay USING (next_on IS NOT NULL);
    CREATE POLICY expired ON work.repeat TO core_relay USING (EXISTS (
      SELECT FROM work.project p WHERE p.org_id = repeat.org_id AND p.id = repeat.project_id));

    ALTER TABLE work.task
      ADD COLUMN repeat_id uuid,
      ADD CONSTRAINT task_repeat FOREIGN KEY (org_id, project_id, repeat_id)
        REFERENCES work.repeat (org_id, project_id, id) ON DELETE SET NULL (repeat_id);
    CREATE INDEX task_by_repeat ON work.task (org_id, repeat_id, number DESC)
      WHERE repeat_id IS NOT NULL;
    """)


def downgrade() -> None:
    raise NotImplementedError("Migrations only move forward; restore from backup instead")
