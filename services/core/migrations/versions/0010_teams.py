"""Teams, and when an administrator took access to a private project."""

from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None

ORG = "nullif(current_setting('app.org_id', true), '')::uuid"


def upgrade() -> None:
    op.execute(f"""
    CREATE TABLE identity.team (
      org_id     uuid        NOT NULL REFERENCES identity.organization (id),
      id         uuid        NOT NULL DEFAULT uuidv7(),
      cell       smallint    NOT NULL DEFAULT 1,
      name       text        NOT NULL CHECK (length(name) BETWEEN 1 AND 100),
      lead_id    uuid,
      version    bigint      NOT NULL DEFAULT 1,
      created_at timestamptz NOT NULL DEFAULT now(),
      PRIMARY KEY (org_id, id)
    );
    CREATE UNIQUE INDEX team_name ON identity.team (org_id, lower(name));

    CREATE TABLE identity.team_member (
      org_id  uuid     NOT NULL,
      team_id uuid     NOT NULL,
      user_id uuid     NOT NULL,
      cell    smallint NOT NULL DEFAULT 1,
      PRIMARY KEY (org_id, team_id, user_id),
      FOREIGN KEY (org_id, team_id) REFERENCES identity.team (org_id, id) ON DELETE CASCADE,
      FOREIGN KEY (org_id, user_id) REFERENCES identity.membership (org_id, user_id)
    );
    CREATE INDEX team_of_person ON identity.team_member (org_id, user_id);

    ALTER TABLE identity.team        ENABLE ROW LEVEL SECURITY;
    ALTER TABLE identity.team        FORCE  ROW LEVEL SECURITY;
    ALTER TABLE identity.team_member ENABLE ROW LEVEL SECURITY;
    ALTER TABLE identity.team_member FORCE  ROW LEVEL SECURITY;
    CREATE POLICY org ON identity.team        USING (org_id = {ORG}) WITH CHECK (org_id = {ORG});
    CREATE POLICY org ON identity.team_member USING (org_id = {ORG}) WITH CHECK (org_id = {ORG});

    ALTER TABLE work.project_member
      ADD COLUMN version bigint NOT NULL DEFAULT 1,
      ADD COLUMN took_access_at timestamptz;
    COMMENT ON COLUMN work.project_member.took_access_at IS
      'Set when an administrator let themself in, so that the leads can see it';
    """)


def downgrade() -> None:
    raise NotImplementedError("Migrations only move forward; restore from backup instead")
