"""When the certificate of a SAML system ends, so its owner can be told in time."""

from alembic import op

revision = "0040"
down_revision = "0039"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE identity.sso ADD COLUMN certificate_until timestamptz")


def downgrade() -> None:
    raise NotImplementedError("Migrations only move forward; restore from backup instead")
