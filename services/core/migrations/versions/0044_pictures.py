"""A picture of a person, which they choose themself."""

from alembic import op

revision = "0044"
down_revision = "0043"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
    -- Small, so it stays here with the account: one thing to back up, and one to delete. Belongs to
    -- no organization. Who may see it is asked where it is read
    CREATE TABLE identity.picture (
      user_id    uuid        PRIMARY KEY REFERENCES identity.user_account (id),
      image      bytea       NOT NULL CHECK (octet_length(image) <= 200000),
      changed_at timestamptz NOT NULL DEFAULT now()
    );
    ALTER TABLE identity.picture ENABLE ROW LEVEL SECURITY;
    ALTER TABLE identity.picture FORCE  ROW LEVEL SECURITY;
    CREATE POLICY application ON identity.picture TO module_identity USING (true) WITH CHECK (true);
    GRANT SELECT, INSERT, UPDATE, DELETE ON identity.picture TO module_identity;
    """)


def downgrade() -> None:
    raise NotImplementedError("Migrations only move forward; restore from backup instead")
