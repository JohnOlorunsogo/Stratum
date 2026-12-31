"""What it takes to draft a status with AI, and to say later that it was."""

from alembic import op

revision = "0052"
down_revision = "0051"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
    -- Where the person is who asked. What is late depends on it
    ALTER TABLE ai.run ADD COLUMN today date NOT NULL
      DEFAULT CAST(now() AT TIME ZONE 'UTC' AS date);

    -- The request to AI that drafted it, if one did. An id of another module, so no foreign key
    ALTER TABLE work.project_update ADD COLUMN ai_run_id uuid;
    """)


def downgrade() -> None:
    raise NotImplementedError("Migrations only move forward; restore from backup instead")
