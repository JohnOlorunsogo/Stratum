"""What the owners let administrators see on their dashboard."""

from alembic import op

revision = "0045"
down_revision = "0044"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
    -- One for all administrators of an organization. Without a row: what `Sharing` says is usual
    CREATE TABLE platform.dashboard_sharing (
      org_id     uuid        PRIMARY KEY,
      cell       smallint    NOT NULL DEFAULT 1,
      version    bigint      NOT NULL DEFAULT 1,
      presence   boolean     NOT NULL,
      sign_in    boolean     NOT NULL,
      timesheets boolean     NOT NULL,
      hours      boolean     NOT NULL,
      projects   boolean     NOT NULL,
      weeks      boolean     NOT NULL,
      milestones boolean     NOT NULL,
      waiting    boolean     NOT NULL,
      budgets    text        NOT NULL CHECK (budgets IN ('off', 'percent', 'amounts')),
      to_bill    boolean     NOT NULL,
      changed_at timestamptz NOT NULL DEFAULT now()
    );
    ALTER TABLE platform.dashboard_sharing ENABLE ROW LEVEL SECURITY;
    ALTER TABLE platform.dashboard_sharing FORCE  ROW LEVEL SECURITY;
    CREATE POLICY org ON platform.dashboard_sharing TO module_platform
      USING      (org_id = nullif(current_setting('app.org_id', true), '')::uuid)
      WITH CHECK (org_id = nullif(current_setting('app.org_id', true), '')::uuid);
    GRANT SELECT, INSERT, UPDATE ON platform.dashboard_sharing TO module_platform;
    SELECT kit.erasable('platform.dashboard_sharing');

    -- A few among all tasks, looked for in every project at once
    CREATE INDEX task_milestones ON work.task (org_id, due_on)
      WHERE milestone AND deleted_at IS NULL;
    CREATE INDEX task_for_client ON work.task (org_id, project_id)
      WHERE waits_for_client AND deleted_at IS NULL;
    """)


def downgrade() -> None:
    raise NotImplementedError("Migrations only move forward; restore from backup instead")
