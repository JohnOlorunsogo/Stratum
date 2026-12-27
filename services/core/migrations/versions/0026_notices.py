"""Notices, and how each person wants to hear of what happens."""

from alembic import op

revision = "0026"
down_revision = "0025"
branch_labels = None
depends_on = None

TABLES = ("notice", "person", "choice")


def upgrade() -> None:
    op.execute("""
    -- One line in someone's list. What belongs together is added to the same one for five minutes.
    -- Ids only: names are read when shown, with permission
    CREATE TABLE notification.notice (
      org_id     uuid        NOT NULL,
      id         uuid        NOT NULL DEFAULT uuidv7(),
      cell       smallint    NOT NULL DEFAULT 1,
      user_id    uuid        NOT NULL,
      kind       text        NOT NULL CHECK (kind IN ('assigned', 'mentioned', 'commented',
                                                      'approval', 'due', 'status', 'budget')),
      -- Which case of its kind
      what       text        NOT NULL DEFAULT '',
      project_id uuid        NOT NULL,
      about      text        NOT NULL CHECK (about IN ('project', 'task', 'file', 'timesheet')),
      -- The first few of them, and how many there are
      about_ids  uuid[]      NOT NULL,
      count      integer     NOT NULL DEFAULT 1,
      -- Who did it. Empty for what the system did
      actor_ids  uuid[]      NOT NULL DEFAULT '{}',
      -- The newest of them, to go straight to it
      comment_id uuid,
      first_at   timestamptz NOT NULL,
      last_at    timestamptz NOT NULL,
      read_at    timestamptz,
      -- False when the person wants it by email only
      listed     boolean     NOT NULL,
      -- Null when no email is to come, or it was sent
      email_at   timestamptz,
      PRIMARY KEY (org_id, id)
    );
    CREATE INDEX notice_list ON notification.notice (org_id, user_id, last_at DESC, id DESC)
      WHERE listed;
    CREATE INDEX notice_open ON notification.notice (org_id, user_id, first_at)
      WHERE read_at IS NULL;
    CREATE INDEX notice_to_email ON notification.notice (email_at) WHERE email_at IS NOT NULL;
    CREATE INDEX notice_old ON notification.notice (last_at);

    CREATE TABLE notification.person (
      org_id     uuid        NOT NULL,
      user_id    uuid        NOT NULL,
      cell       smallint    NOT NULL DEFAULT 1,
      zone       text        NOT NULL,
      -- No email between these, on the person's own clock
      quiet_from time,
      quiet_to   time,
      -- One email a day at this time, in place of one for each notice
      digest_at  time,
      -- When to look next for what is due
      remind_at  timestamptz NOT NULL,
      version    bigint      NOT NULL DEFAULT 1,
      PRIMARY KEY (org_id, user_id),
      CHECK ((quiet_from IS NULL) = (quiet_to IS NULL))
    );
    CREATE INDEX person_to_remind ON notification.person (remind_at);

    -- Only what differs from the usual. Without a project it is for all of them
    CREATE TABLE notification.choice (
      org_id     uuid        NOT NULL,
      user_id    uuid        NOT NULL,
      project_id uuid,
      cell       smallint    NOT NULL DEFAULT 1,
      kinds      jsonb       NOT NULL,
      UNIQUE NULLS NOT DISTINCT (org_id, user_id, project_id)
    );

    -- The jobs find their work over all organizations, and then act within one
    GRANT SELECT (org_id, id, user_id, email_at, last_at), DELETE
      ON notification.notice TO core_relay;
    GRANT SELECT (org_id, user_id, remind_at) ON notification.person TO core_relay;
    GRANT USAGE ON SCHEMA notification TO core_relay;
    CREATE POLICY job ON notification.notice TO core_relay USING (true);
    CREATE POLICY job ON notification.person FOR SELECT TO core_relay USING (true);
    """)
    for table in TABLES:
        op.execute(f"""
        ALTER TABLE notification.{table} ENABLE ROW LEVEL SECURITY;
        ALTER TABLE notification.{table} FORCE  ROW LEVEL SECURITY;
        CREATE POLICY org ON notification.{table} TO module_notification
          USING      (org_id = current_setting('app.org_id')::uuid)
          WITH CHECK (org_id = current_setting('app.org_id')::uuid);
        """)


def downgrade() -> None:
    raise NotImplementedError("Migrations only move forward; restore from backup instead")
