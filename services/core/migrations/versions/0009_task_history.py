"""What changed on projects and tasks, with old and new values. Split by month."""

from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
    ALTER TABLE identity.organization
      ADD COLUMN members_create_projects boolean NOT NULL DEFAULT true;

    CREATE TABLE work.change (
      org_id     uuid        NOT NULL,
      id         uuid        NOT NULL DEFAULT uuidv7(),
      cell       smallint    NOT NULL DEFAULT 1,
      at         timestamptz NOT NULL DEFAULT now(),
      project_id uuid        NOT NULL,
      task_id    uuid,
      actor_id   uuid,
      field      text        NOT NULL CHECK (length(field) <= 60),
      before     jsonb,
      after      jsonb,
      PRIMARY KEY (org_id, at, id)
    ) PARTITION BY RANGE (at);
    CREATE INDEX change_task ON work.change (org_id, task_id, at, id);
    CREATE INDEX change_project ON work.change (org_id, project_id, at, id);

    ALTER TABLE work.change ENABLE ROW LEVEL SECURITY;
    ALTER TABLE work.change FORCE  ROW LEVEL SECURITY;
    CREATE POLICY org ON work.change TO module_work
      USING      (org_id = current_setting('app.org_id')::uuid)
      WITH CHECK (org_id = current_setting('app.org_id')::uuid);
    -- Written once. No role that serves requests may change or delete it
    REVOKE UPDATE, DELETE ON work.change FROM module_work;

    -- Background calls this every day, so there is always a month ready
    CREATE FUNCTION work.prepare_change_months(ahead integer) RETURNS integer
      LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
      DECLARE
        first date := date_trunc('month', now() AT TIME ZONE 'UTC')::date;
        month date;
        name  text;
        made  integer := 0;
      BEGIN
        FOR n IN 0..least(ahead, 24) LOOP
          month := (first + make_interval(months => n))::date;
          name := 'change_' || to_char(month, 'YYYY_MM');
          IF to_regclass('work.' || name) IS NULL THEN
            EXECUTE format(
              'CREATE TABLE work.%I PARTITION OF work.change FOR VALUES FROM (%L) TO (%L)',
              name, to_char(month, 'YYYY-MM-DD') || ' 00:00+00',
              to_char(month + interval '1 month', 'YYYY-MM-DD') || ' 00:00+00');
            -- Reached only through the whole table, whose rules then apply
            EXECUTE format('REVOKE ALL ON work.%I FROM module_work', name);
            EXECUTE format('ALTER TABLE work.%I ENABLE ROW LEVEL SECURITY', name);
            EXECUTE format('ALTER TABLE work.%I FORCE ROW LEVEL SECURITY', name);
            made := made + 1;
          END IF;
        END LOOP;
        RETURN made;
      END $$;
    REVOKE ALL ON FUNCTION work.prepare_change_months FROM PUBLIC;
    GRANT USAGE ON SCHEMA work TO core_relay;
    GRANT EXECUTE ON FUNCTION work.prepare_change_months TO core_relay;
    SELECT work.prepare_change_months(12);

    CREATE INDEX project_member_principal
      ON work.project_member (org_id, principal_kind, principal_id);
    CREATE INDEX project_name ON work.project (org_id, name, id) WHERE deleted_at IS NULL;
    """)


def downgrade() -> None:
    raise NotImplementedError("Migrations only move forward; restore from backup instead")
