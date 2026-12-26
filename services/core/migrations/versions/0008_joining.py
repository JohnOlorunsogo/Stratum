"""Rules of an organization, and the ways to join one."""

from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None

ORG = "nullif(current_setting('app.org_id', true), '')::uuid"
ME = "nullif(current_setting('app.user_id', true), '')::uuid"
MY_EMAIL = f"(SELECT u.email FROM identity.user_account u WHERE u.id = {ME})"


def tenant(table: str) -> str:
    return f"""
    ALTER TABLE identity.{table} ENABLE ROW LEVEL SECURITY;
    ALTER TABLE identity.{table} FORCE  ROW LEVEL SECURITY;
    CREATE POLICY org ON identity.{table} USING (org_id = {ORG}) WITH CHECK (org_id = {ORG});
    """


def upgrade() -> None:
    op.execute(f"""
    ALTER TABLE identity.organization
      ADD COLUMN require_second_factor boolean NOT NULL DEFAULT false,
      ADD COLUMN max_session_secs integer CHECK (max_session_secs BETWEEN 3600 AND 2592000),
      ADD COLUMN held_reason text,
      ADD COLUMN created_by uuid,
      ADD COLUMN created_from text;
    CREATE INDEX ON identity.organization (created_at) WHERE status = 'held';

    ALTER TABLE identity.membership ADD COLUMN locked_at timestamptz;
    COMMENT ON COLUMN identity.membership.locked_at IS
      'Set when another organization approved a reset of this account. An administrator here '
      'must unlock it';

    CREATE TABLE identity.invitation (
      id           uuid        PRIMARY KEY DEFAULT uuidv7(),
      org_id       uuid        NOT NULL REFERENCES identity.organization (id),
      email        text        NOT NULL CHECK (length(email) <= 320 AND email = lower(email)),
      role         text        NOT NULL CHECK (role IN ('owner', 'administrator', 'member')),
      invited_by   uuid        NOT NULL,
      created_at   timestamptz NOT NULL DEFAULT now(),
      sent_at      timestamptz NOT NULL DEFAULT now(),
      expires_at   timestamptz NOT NULL,
      accepted_at  timestamptz,
      withdrawn_at timestamptz
    );
    CREATE UNIQUE INDEX one_open_invitation ON identity.invitation (org_id, email)
      WHERE accepted_at IS NULL AND withdrawn_at IS NULL;
    CREATE INDEX ON identity.invitation (email) WHERE accepted_at IS NULL AND withdrawn_at IS NULL;
    {tenant("invitation")}
    CREATE POLICY mine ON identity.invitation FOR SELECT USING (email = {MY_EMAIL});

    CREATE TABLE identity.domain (
      id            uuid        PRIMARY KEY DEFAULT uuidv7(),
      org_id        uuid        NOT NULL REFERENCES identity.organization (id),
      name          text        NOT NULL CHECK (length(name) <= 253 AND name = lower(name)),
      joining       text        NOT NULL DEFAULT 'off'
                                CHECK (joining IN ('off', 'request', 'automatic')),
      version       bigint      NOT NULL DEFAULT 1,
      created_at    timestamptz NOT NULL DEFAULT now(),
      verified_at   timestamptz,
      checked_at    timestamptz,
      failing_since timestamptz,
      UNIQUE (org_id, name)
    );
    -- Two organizations cannot both hold a domain, whoever asks first
    CREATE UNIQUE INDEX one_holder ON identity.domain (name) WHERE verified_at IS NOT NULL;
    {tenant("domain")}
    CREATE POLICY mine ON identity.domain FOR SELECT
      USING (verified_at IS NOT NULL AND joining <> 'off'
             AND name = split_part({MY_EMAIL}, '@', 2));

    CREATE TABLE identity.join_request (
      id         uuid        PRIMARY KEY DEFAULT uuidv7(),
      org_id     uuid        NOT NULL REFERENCES identity.organization (id),
      user_id    uuid        NOT NULL REFERENCES identity.user_account (id),
      created_at timestamptz NOT NULL DEFAULT now(),
      decided_at timestamptz,
      decided_by uuid,
      approved   boolean
    );
    CREATE UNIQUE INDEX one_open_request ON identity.join_request (org_id, user_id)
      WHERE decided_at IS NULL;
    {tenant("join_request")}
    CREATE POLICY mine ON identity.join_request FOR SELECT USING (user_id = {ME});

    -- Someone may see the name of an organization that invited them or takes their domain
    CREATE POLICY offered ON identity.organization FOR SELECT
      USING (status = 'active' AND (
        id IN (SELECT i.org_id FROM identity.invitation i
               WHERE i.email = {MY_EMAIL} AND i.accepted_at IS NULL AND i.withdrawn_at IS NULL)
        OR id IN (SELECT d.org_id FROM identity.domain d
                  WHERE d.name = split_part({MY_EMAIL}, '@', 2)
                    AND d.verified_at IS NOT NULL AND d.joining <> 'off')));

    -- To notice someone creating many organizations. Gives counts only, so it reveals nothing.
    CREATE FUNCTION identity.recent_organizations(person uuid, network text,
                                                  OUT by_person bigint, OUT by_network bigint)
      LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
        SELECT count(*) FILTER (WHERE created_by = person),
               count(*) FILTER (WHERE created_from = network)
        FROM identity.organization WHERE created_at > now() - interval '24 hours'
      $$;
    REVOKE ALL ON FUNCTION identity.recent_organizations FROM PUBLIC;
    GRANT EXECUTE ON FUNCTION identity.recent_organizations TO module_identity;
    CREATE POLICY counting ON identity.organization FOR SELECT TO core_owner USING (true);

    -- Operators review held organizations and check domains across all of them. They use their
    -- own role, which no request can take.
    GRANT USAGE ON SCHEMA identity TO core_relay;
    GRANT SELECT (id, name, status, held_reason, created_at, created_by)
      ON identity.organization TO core_relay;
    CREATE POLICY operator ON identity.organization FOR SELECT TO core_relay USING (true);
    GRANT SELECT (id, org_id, name, verified_at, checked_at, failing_since)
      ON identity.domain TO core_relay;
    CREATE POLICY operator ON identity.domain FOR SELECT TO core_relay USING (true);
    """)


def downgrade() -> None:
    raise NotImplementedError("Migrations only move forward; restore from backup instead")
