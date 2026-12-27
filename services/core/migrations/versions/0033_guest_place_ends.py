"""Each place a guest is invited to ends by itself. Renewing one must not bring back another."""

from alembic import op

revision = "0033"
down_revision = "0032"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
    -- The owner of the table is held by its row security too
    ALTER TABLE identity.guest_place NO FORCE ROW LEVEL SECURITY;
    ALTER TABLE identity.invitation  NO FORCE ROW LEVEL SECURITY;
    ALTER TABLE identity.guest_place ADD COLUMN expires_at timestamptz;
    UPDATE identity.guest_place g SET expires_at = i.expires_at
      FROM identity.invitation i WHERE i.id = g.invitation_id;
    ALTER TABLE identity.guest_place ALTER COLUMN expires_at SET NOT NULL;
    ALTER TABLE identity.guest_place FORCE ROW LEVEL SECURITY;
    ALTER TABLE identity.invitation  FORCE ROW LEVEL SECURITY;
    """)


def downgrade() -> None:
    raise NotImplementedError("Migrations only move forward; restore from backup instead")
