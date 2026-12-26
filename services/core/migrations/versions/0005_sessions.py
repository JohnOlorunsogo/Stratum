"""Sessions with a short access token and a refresh token that works once."""

from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
    -- Old sessions cannot be carried over: everyone signs in again
    DROP TABLE identity.session;

    -- A row is a whole family. Refresh tokens are numbered and signed, so none is stored:
    -- a number below refresh_count was used before.
    CREATE TABLE identity.session (
      id            uuid        PRIMARY KEY DEFAULT uuidv7(),
      user_id       uuid        NOT NULL REFERENCES identity.user_account (id),
      refresh_count integer     NOT NULL DEFAULT 0,
      refreshed_at  timestamptz NOT NULL DEFAULT now(),
      started_at    timestamptz NOT NULL DEFAULT now(),
      confirmed_at  timestamptz NOT NULL DEFAULT now(),
      methods       text[]      NOT NULL,
      strong        boolean     NOT NULL,
      device        text        NOT NULL,
      ip            text,
      expires_at    timestamptz NOT NULL,
      ended_at      timestamptz,
      end_reason    text        CHECK (end_reason IN
                                  ('sign_out', 'ended_by_user', 'reused', 'reset', 'changed'))
    );
    CREATE INDEX ON identity.session (user_id) WHERE ended_at IS NULL;
    COMMENT ON COLUMN identity.session.strong IS 'Signed in with two factors';
    COMMENT ON COLUMN identity.session.confirmed_at IS 'When the person last proved who they are';

    -- The only sessions that count: not ended, not run out, used in the last 7 days
    CREATE VIEW identity.live_session WITH (security_invoker) AS
      SELECT s.* FROM identity.session s
      JOIN identity.user_account u ON u.id = s.user_id AND u.deleted_at IS NULL
      WHERE s.ended_at IS NULL AND s.expires_at > now()
        AND s.refreshed_at > now() - interval '7 days';

    CREATE TABLE identity.device (
      user_id    uuid        NOT NULL REFERENCES identity.user_account (id),
      token_hash bytea       NOT NULL,
      seen_at    timestamptz NOT NULL DEFAULT now(),
      PRIMARY KEY (user_id, token_hash)
    );
    """)


def downgrade() -> None:
    raise NotImplementedError("Migrations only move forward; restore from backup instead")
