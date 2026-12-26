"""Events about a person rather than an organization, and email."""

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
    -- Some events belong to a person and no organization. They carry the all-zero id.
    ALTER POLICY write_own_org ON events.outbox
      WITH CHECK (org_id = coalesce(nullif(current_setting('app.org_id', true), ''),
                                    '00000000-0000-0000-0000-000000000000')::uuid);

    -- What to send. Links are worked out when the email is sent, so none is stored here.
    CREATE TABLE identity.mail (
      id         uuid        PRIMARY KEY DEFAULT uuidv7(),
      kind       text        NOT NULL,
      recipient  text        NOT NULL,
      params     jsonb       NOT NULL DEFAULT '{}',
      created_at timestamptz NOT NULL DEFAULT now()
    );
    CREATE INDEX ON identity.mail (created_at);

    CREATE SCHEMA notification;
    GRANT USAGE ON SCHEMA notification TO module_notification;
    ALTER DEFAULT PRIVILEGES IN SCHEMA notification
      GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO module_notification;

    -- Holds no address: the mail id leads to it for as long as the mail is kept
    CREATE TABLE notification.delivery (
      id      uuid        PRIMARY KEY DEFAULT uuidv7(),
      org_id  uuid        NOT NULL,
      mail_id uuid        NOT NULL,
      kind    text        NOT NULL,
      result  text        NOT NULL CHECK (result IN ('sent', 'refused')),
      at      timestamptz NOT NULL DEFAULT now()
    );
    CREATE INDEX ON notification.delivery (org_id, mail_id);
    ALTER TABLE notification.delivery ENABLE ROW LEVEL SECURITY;
    ALTER TABLE notification.delivery FORCE  ROW LEVEL SECURITY;
    CREATE POLICY org ON notification.delivery
      USING      (org_id = nullif(current_setting('app.org_id', true), '')::uuid)
      WITH CHECK (org_id = nullif(current_setting('app.org_id', true), '')::uuid);
    """)


def downgrade() -> None:
    raise NotImplementedError("Migrations only move forward; restore from backup instead")
