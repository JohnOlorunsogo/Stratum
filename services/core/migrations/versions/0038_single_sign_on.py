"""An organization's own sign-in system, and what a session that came through it may enter."""

from alembic import op

revision = "0038"
down_revision = "0037"
branch_labels = None
depends_on = None

ORG = "nullif(current_setting('app.org_id', true), '')::uuid"


def tenant(table: str, rights: str) -> str:
    return f"""
    ALTER TABLE identity.{table} ENABLE ROW LEVEL SECURITY;
    ALTER TABLE identity.{table} FORCE  ROW LEVEL SECURITY;
    CREATE POLICY org ON identity.{table} TO module_identity
      USING (org_id = {ORG}) WITH CHECK (org_id = {ORG});
    GRANT {rights} ON identity.{table} TO module_identity;
    """


def upgrade() -> None:
    op.execute(f"""
    -- own: the person proved who they are to us, and not only to an organization's system.
    -- through: by organization, when they last came through its system
    ALTER TABLE identity.session
      ADD COLUMN own     boolean NOT NULL DEFAULT true,
      ADD COLUMN through jsonb   NOT NULL DEFAULT '{{}}';
    CREATE OR REPLACE VIEW identity.live_session WITH (security_invoker) AS
      SELECT s.* FROM identity.session s
      JOIN identity.user_account u ON u.id = s.user_id AND u.deleted_at IS NULL
      WHERE s.ended_at IS NULL AND s.expires_at > now()
        AND s.refreshed_at > now() - interval '7 days';

    -- Here and not with the settings below, because every request needs them.
    -- sso_since: it works, and whoever came through it earlier has to do so again
    ALTER TABLE identity.organization
      ADD COLUMN sso_since   timestamptz,
      ADD COLUMN require_sso boolean NOT NULL DEFAULT false,
      ADD CHECK (sso_since IS NOT NULL OR NOT require_sso);

    CREATE TABLE identity.sso (
      org_id        uuid        PRIMARY KEY,
      cell          smallint    NOT NULL DEFAULT 1,
      kind          text        NOT NULL CHECK (kind IN ('oidc', 'saml')),
      issuer        text        NOT NULL,
      client_id     text        NOT NULL,
      sealed_secret bytea       NOT NULL,
      -- Whether someone new at its domain becomes a member by coming through it
      adds_people   boolean     NOT NULL DEFAULT true,
      tested_at     timestamptz,
      tested_as     text,
      version       bigint      NOT NULL DEFAULT 1,
      created_at    timestamptz NOT NULL DEFAULT now()
    );
    {tenant("sso", "SELECT, INSERT, UPDATE, DELETE")}

    -- Who is who over there. Matched by their permanent id, because an email can change hands
    CREATE TABLE identity.sso_person (
      org_id     uuid        NOT NULL,
      subject    text        NOT NULL CHECK (length(subject) <= 500),
      cell       smallint    NOT NULL DEFAULT 1,
      user_id    uuid        NOT NULL,
      created_at timestamptz NOT NULL DEFAULT now(),
      PRIMARY KEY (org_id, subject),
      UNIQUE (org_id, user_id)
    );
    {tenant("sso_person", "SELECT, INSERT, DELETE")}

    -- From an address someone types to the system that answers for it. Gives only an id
    CREATE FUNCTION identity.org_with_sso(at text) RETURNS uuid
      LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
        SELECT o.id FROM identity.domain d JOIN identity.organization o ON o.id = d.org_id
        WHERE d.name = at AND d.verified_at IS NOT NULL AND o.sso_since IS NOT NULL
          AND o.status = 'active'
      $$;
    REVOKE ALL ON FUNCTION identity.org_with_sso FROM PUBLIC;
    GRANT EXECUTE ON FUNCTION identity.org_with_sso TO module_identity;
    CREATE POLICY finding ON identity.domain FOR SELECT TO core_owner USING (true);
    """)


def downgrade() -> None:
    raise NotImplementedError("Migrations only move forward; restore from backup instead")
