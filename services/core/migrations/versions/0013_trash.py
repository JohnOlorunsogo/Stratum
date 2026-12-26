"""Archived projects, the trash, and the role that empties it."""

from alembic import op

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None

EVERY = ("project", "project_member", "workflow_status", "task", "task_contributor", "label",
         "task_label", "client", "client_contact", "project_update")  # fmt: skip
OF_PROJECT = ("project_member", "workflow_status", "label", "project_update")
# An hour more than people are promised, so nothing is restored while it is being removed
EXPIRED = "deleted_at < now() - interval '30 days 1 hour'"


def upgrade() -> None:
    op.execute("""
    ALTER TABLE work.project
      ADD COLUMN archived_at timestamptz,
      ADD COLUMN deleted_by  uuid;
    ALTER TABLE work.task
      ADD COLUMN deleted_by   uuid,
      -- The task someone put in the trash. Its subtasks went along, and come back with it
      ADD COLUMN trashed_with uuid;
    CREATE INDEX task_trash ON work.task (org_id, project_id, trashed_with)
      WHERE deleted_at IS NOT NULL;
    CREATE INDEX task_expired ON work.task (deleted_at) WHERE deleted_at IS NOT NULL;
    CREATE INDEX project_expired ON work.project (deleted_at) WHERE deleted_at IS NOT NULL;
    CREATE UNIQUE INDEX status_name ON work.workflow_status (org_id, project_id, lower(name));
    """)
    # Until now these named no role, so they would also speak for the one below
    for table in EVERY:
        op.execute(f"ALTER POLICY org ON work.{table} TO module_work")
    # The clean-up crosses organizations, so it has its own role, which no request can take.
    # That role can neither read content nor reach anything that has not expired.
    op.execute(f"""
    GRANT SELECT (org_id, id, deleted_at), DELETE ON work.project TO core_relay;
    CREATE POLICY expired ON work.project TO core_relay USING ({EXPIRED});
    GRANT SELECT (org_id, id, project_id, trashed_with, deleted_at), DELETE
      ON work.task TO core_relay;
    CREATE POLICY expired ON work.task TO core_relay USING ({EXPIRED} OR EXISTS (
      SELECT FROM work.project p WHERE p.org_id = task.org_id AND p.id = task.project_id));
    GRANT SELECT (org_id, project_id, task_id), DELETE ON work.change TO core_relay;
    CREATE POLICY expired ON work.change TO core_relay USING (EXISTS (
      SELECT FROM work.project p WHERE p.org_id = change.org_id AND p.id = change.project_id)
      OR EXISTS (
      SELECT FROM work.task t WHERE t.org_id = change.org_id AND t.id = change.task_id));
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
