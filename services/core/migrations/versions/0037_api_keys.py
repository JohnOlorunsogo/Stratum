"""Keys for programs that act for a person in one organization."""

from alembic import op

revision = "0037"
down_revision = "0036"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
    CREATE TABLE identity.api_key (
      org_id       uuid        NOT NULL,
      id           uuid        NOT NULL,
      cell         smallint    NOT NULL DEFAULT 1,
      user_id      uuid        NOT NULL,
      name         text        NOT NULL CHECK (length(name) BETWEEN 1 AND 100),
      -- How it begins, to tell one from another. The key itself is shown once and not kept
      starts_with  text        NOT NULL,
      hash         bytea       NOT NULL,
      may_write    boolean     NOT NULL,
      created_at   timestamptz NOT NULL DEFAULT now(),
      expires_at   timestamptz NOT NULL CHECK (expires_at <= created_at + interval '366 days'),
      ended_at     timestamptz,
      last_used_at timestamptz,
      last_ip      text,
      PRIMARY KEY (org_id, id),
      UNIQUE (org_id, hash)
    );
    CREATE INDEX ON identity.api_key (user_id) WHERE ended_at IS NULL;
    ALTER TABLE identity.api_key ENABLE ROW LEVEL SECURITY;
    ALTER TABLE identity.api_key FORCE  ROW LEVEL SECURITY;
    CREATE POLICY org ON identity.api_key TO module_identity
      USING      (org_id = nullif(current_setting('app.org_id', true), '')::uuid)
      WITH CHECK (org_id = nullif(current_setting('app.org_id', true), '')::uuid);
    GRANT SELECT, INSERT, UPDATE ON identity.api_key TO module_identity;
    """)


def downgrade() -> None:
    raise NotImplementedError("Migrations only move forward; restore from backup instead")
