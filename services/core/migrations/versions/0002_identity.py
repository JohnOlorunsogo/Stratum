"""Users, sessions, organizations and memberships."""

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
    CREATE SCHEMA identity;
    GRANT USAGE ON SCHEMA identity TO module_identity;
    ALTER DEFAULT PRIVILEGES IN SCHEMA identity
      GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO module_identity;

    -- People exist without an organization, so these three carry no org_id
    CREATE TABLE identity.user_account (
      id         uuid        PRIMARY KEY DEFAULT uuidv7(),
      email      text        NOT NULL CHECK (length(email) <= 320 AND email = lower(email)),
      name       text        NOT NULL CHECK (length(name) BETWEEN 1 AND 200),
      locale     text        NOT NULL DEFAULT 'en',
      time_zone  text        NOT NULL DEFAULT 'UTC',
      version    bigint      NOT NULL DEFAULT 1,
      created_at timestamptz NOT NULL DEFAULT now(),
      deleted_at timestamptz
    );
    CREATE UNIQUE INDEX ON identity.user_account (email) WHERE deleted_at IS NULL;

    CREATE TABLE identity.credential (
      id           uuid        PRIMARY KEY DEFAULT uuidv7(),
      user_id      uuid        NOT NULL REFERENCES identity.user_account (id),
      kind         text        NOT NULL CHECK (kind IN ('password', 'passkey', 'provider')),
      secret_hash  text,
      created_at   timestamptz NOT NULL DEFAULT now(),
      last_used_at timestamptz
    );
    CREATE UNIQUE INDEX ON identity.credential (user_id) WHERE kind = 'password';

    CREATE TABLE identity.session (
      id         uuid        PRIMARY KEY DEFAULT uuidv7(),
      user_id    uuid        NOT NULL REFERENCES identity.user_account (id),
      token_hash bytea       NOT NULL UNIQUE,
      created_at timestamptz NOT NULL DEFAULT now(),
      expires_at timestamptz NOT NULL,
      ended_at   timestamptz
    );
    CREATE INDEX ON identity.session (user_id) WHERE ended_at IS NULL;

    CREATE TABLE identity.organization (
      id         uuid        PRIMARY KEY DEFAULT uuidv7(),
      cell       smallint    NOT NULL DEFAULT 1,
      region     text        NOT NULL DEFAULT 'eu',
      name       text        NOT NULL CHECK (length(name) BETWEEN 1 AND 200),
      plan       text        NOT NULL DEFAULT 'trial',
      status     text        NOT NULL DEFAULT 'active'
                             CHECK (status IN ('held', 'active', 'suspended', 'closed')),
      version    bigint      NOT NULL DEFAULT 1,
      created_at timestamptz NOT NULL DEFAULT now()
    );

    CREATE TABLE identity.membership (
      org_id     uuid        NOT NULL REFERENCES identity.organization (id),
      user_id    uuid        NOT NULL REFERENCES identity.user_account (id),
      cell       smallint    NOT NULL DEFAULT 1,
      role       text        NOT NULL
                             CHECK (role IN ('owner', 'administrator', 'member', 'guest')),
      extras     text[]      NOT NULL DEFAULT '{}'
                             CHECK (extras <@ ARRAY['finance', 'billing', 'auditor']),
      version    bigint      NOT NULL DEFAULT 1,
      created_at timestamptz NOT NULL DEFAULT now(),
      ended_at   timestamptz,
      PRIMARY KEY (org_id, user_id),
      CHECK (role <> 'guest' OR extras = '{}')
    );
    CREATE INDEX ON identity.membership (user_id) WHERE ended_at IS NULL;

    -- A person may read their own memberships in every organization, to switch between them.
    -- Writing always needs the organization to be set.
    ALTER TABLE identity.membership ENABLE ROW LEVEL SECURITY;
    ALTER TABLE identity.membership FORCE  ROW LEVEL SECURITY;
    CREATE POLICY org ON identity.membership
      USING      (org_id = nullif(current_setting('app.org_id', true), '')::uuid)
      WITH CHECK (org_id = nullif(current_setting('app.org_id', true), '')::uuid);
    CREATE POLICY own ON identity.membership FOR SELECT
      USING (user_id = nullif(current_setting('app.user_id', true), '')::uuid);

    ALTER TABLE identity.organization ENABLE ROW LEVEL SECURITY;
    ALTER TABLE identity.organization FORCE  ROW LEVEL SECURITY;
    CREATE POLICY org ON identity.organization
      USING      (id = nullif(current_setting('app.org_id', true), '')::uuid)
      WITH CHECK (id = nullif(current_setting('app.org_id', true), '')::uuid);
    CREATE POLICY own ON identity.organization FOR SELECT
      USING (id IN (SELECT m.org_id FROM identity.membership m
                    WHERE m.user_id = nullif(current_setting('app.user_id', true), '')::uuid
                      AND m.ended_at IS NULL));
    """)


def downgrade() -> None:
    raise NotImplementedError("Migrations only move forward; restore from backup instead")
