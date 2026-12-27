"""What clients may see: tasks, and exact versions of files. Everything starts internal."""

from alembic import op

revision = "0030"
down_revision = "0029"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
    ALTER TABLE work.task
      -- Written for the client. The description never is
      ADD COLUMN client_note      text    CHECK (length(client_note) BETWEEN 1 AND 2000),
      -- It is their turn
      ADD COLUMN waits_for_client boolean NOT NULL DEFAULT false,
      -- A milestone that is only done once the client says so
      ADD COLUMN needs_approval   boolean NOT NULL DEFAULT false,
      -- What became of the newest round. The collaboration module keeps them all
      ADD COLUMN approval         text
                 CHECK (approval IN ('asked', 'approved', 'changes_requested')),
      ADD CONSTRAINT waits_when_shared CHECK (client_visible OR NOT waits_for_client),
      ADD CONSTRAINT milestones_are_approved CHECK (milestone OR NOT needs_approval);
    CREATE INDEX task_shared ON work.task (org_id, project_id)
      WHERE client_visible AND deleted_at IS NULL;

    ALTER TABLE file.version
      ADD COLUMN shared_at timestamptz,
      ADD COLUMN shared_by uuid,
      ADD CHECK ((shared_at IS NULL) = (shared_by IS NULL)),
      ADD CHECK (shared_at IS NULL OR state = 'ready');
    CREATE INDEX version_shared ON file.version (org_id, file_id, number)
      WHERE shared_at IS NOT NULL;
    """)


def downgrade() -> None:
    raise NotImplementedError("Migrations only move forward; restore from backup instead")
