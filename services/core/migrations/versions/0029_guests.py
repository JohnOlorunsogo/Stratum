"""Clients join as guests, invited to a project and not to the organization."""

from alembic import op

revision = "0029"
down_revision = "0028"
branch_labels = None
depends_on = None

ORG = "nullif(current_setting('app.org_id', true), '')::uuid"


def upgrade() -> None:
    op.execute(f"""
    ALTER TABLE identity.invitation DROP CONSTRAINT invitation_role_check;
    ALTER TABLE identity.invitation ADD CONSTRAINT invitation_role_check
      CHECK (role IN ('owner', 'administrator', 'member', 'guest'));

    -- Where a guest is invited to. Several leads can each invite the same person to their project
    CREATE TABLE identity.guest_place (
      org_id        uuid        NOT NULL,
      invitation_id uuid        NOT NULL REFERENCES identity.invitation (id) ON DELETE CASCADE,
      -- Of the work module
      project_id    uuid        NOT NULL,
      invited_by    uuid        NOT NULL,
      created_at    timestamptz NOT NULL DEFAULT now(),
      PRIMARY KEY (org_id, invitation_id, project_id)
    );
    CREATE INDEX guest_place_of_project ON identity.guest_place (org_id, project_id);
    ALTER TABLE identity.guest_place ENABLE ROW LEVEL SECURITY;
    ALTER TABLE identity.guest_place FORCE  ROW LEVEL SECURITY;
    CREATE POLICY org ON identity.guest_place USING (org_id = {ORG}) WITH CHECK (org_id = {ORG});
    """)


def downgrade() -> None:
    raise NotImplementedError("Migrations only move forward; restore from backup instead")
