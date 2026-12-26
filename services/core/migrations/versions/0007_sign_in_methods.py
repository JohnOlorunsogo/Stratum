"""Ways to sign in, recovery codes, and the steps of a sign-in that is under way."""

from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
    ALTER TABLE identity.credential DROP CONSTRAINT credential_kind_check;
    ALTER TABLE identity.credential
      ADD CONSTRAINT credential_kind_check
        CHECK (kind IN ('password', 'totp', 'passkey', 'google', 'microsoft')),
      ADD COLUMN sealed_secret bytea,
      ADD COLUMN last_step     bigint,
      ADD COLUMN external_id   text,
      ADD COLUMN public_key    bytea,
      ADD COLUMN sign_count    bigint,
      ADD COLUMN name          text CHECK (length(name) BETWEEN 1 AND 100),
      ADD CONSTRAINT credential_complete CHECK (CASE kind
        WHEN 'password' THEN secret_hash IS NOT NULL
        WHEN 'totp'     THEN sealed_secret IS NOT NULL
        WHEN 'passkey'  THEN external_id IS NOT NULL AND public_key IS NOT NULL
        ELSE external_id IS NOT NULL END);
    COMMENT ON COLUMN identity.credential.external_id IS
      'The passkey id, or the permanent account id at the provider. Never an email';
    CREATE UNIQUE INDEX ON identity.credential (user_id, kind) WHERE kind <> 'passkey';
    CREATE UNIQUE INDEX ON identity.credential (kind, external_id) WHERE external_id IS NOT NULL;
    CREATE INDEX ON identity.credential (user_id);

    CREATE TABLE identity.recovery_code (
      user_id    uuid        NOT NULL REFERENCES identity.user_account (id),
      code_hash  bytea       NOT NULL,
      used_at    timestamptz,
      PRIMARY KEY (user_id, code_hash)
    );

    -- One attempt at something that takes several steps. The browser or an email holds a signed
    -- name for it; what it stands for stays here. Each works once and runs out.
    CREATE TABLE identity.flow (
      id         uuid        PRIMARY KEY DEFAULT uuidv7(),
      kind       text        NOT NULL,
      user_id    uuid        REFERENCES identity.user_account (id),
      data       jsonb       NOT NULL DEFAULT '{}',
      failures   integer     NOT NULL DEFAULT 0,
      created_at timestamptz NOT NULL DEFAULT now(),
      expires_at timestamptz NOT NULL,
      used_at    timestamptz
    );
    CREATE INDEX ON identity.flow (expires_at);
    CREATE INDEX ON identity.flow (user_id, kind) WHERE used_at IS NULL;
    """)


def downgrade() -> None:
    raise NotImplementedError("Migrations only move forward; restore from backup instead")
