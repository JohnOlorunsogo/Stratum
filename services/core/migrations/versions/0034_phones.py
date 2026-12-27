"""The app on someone's phone: its sessions, and where to push notices to."""

from alembic import op

revision = "0034"
down_revision = "0033"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
    ALTER TABLE identity.session ADD COLUMN phone boolean NOT NULL DEFAULT false;
    ALTER TABLE identity.session ADD COLUMN refresh_attempt bytea;
    COMMENT ON COLUMN identity.session.refresh_attempt IS
      'Hash of the name a phone gave its last refresh, to repeat it when the reply was lost';
    COMMENT ON COLUMN identity.session.phone IS 'Of the app, which holds its tokens itself';
    CREATE OR REPLACE VIEW identity.live_session WITH (security_invoker) AS
      SELECT s.* FROM identity.session s
      JOIN identity.user_account u ON u.id = s.user_id AND u.deleted_at IS NULL
      WHERE s.ended_at IS NULL AND s.expires_at > now()
        AND s.refreshed_at > now() - interval '7 days';

    -- Tied to a session, so whatever ends that ends the pushes too
    CREATE TABLE identity.push_address (
      session_id uuid        PRIMARY KEY REFERENCES identity.session (id) ON DELETE CASCADE,
      user_id    uuid        NOT NULL REFERENCES identity.user_account (id),
      platform   text        NOT NULL CHECK (platform IN ('ios', 'android')),
      -- Built for testing, which Apple serves from another address
      sandbox    boolean     NOT NULL,
      token      text        NOT NULL,
      changed_at timestamptz NOT NULL DEFAULT now(),
      -- One phone. Whoever signs in there next takes it over
      UNIQUE (platform, token)
    );
    CREATE INDEX ON identity.push_address (user_id);

    ALTER TABLE notification.notice ADD COLUMN push_at timestamptz;
    COMMENT ON COLUMN notification.notice.push_at IS 'Null when none is to come, or it was sent';
    CREATE INDEX notice_to_push ON notification.notice (push_at) WHERE push_at IS NOT NULL;
    GRANT SELECT (push_at) ON notification.notice TO core_relay;
    """)


def downgrade() -> None:
    raise NotImplementedError("Migrations only move forward; restore from backup instead")
