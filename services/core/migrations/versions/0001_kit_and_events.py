"""Shared tables: safe repeats, outbox, event log and reader positions."""

from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

MODULES = ", ".join(
    f"module_{m}"
    for m in (
        "identity",
        "work",
        "time_budget",
        "collaboration",
        "file",
        "notification",
        "platform",
    )
)


def upgrade() -> None:
    op.execute(f"""
    REVOKE ALL ON SCHEMA public FROM PUBLIC;
    CREATE SCHEMA kit;
    CREATE SCHEMA events;
    GRANT USAGE ON SCHEMA kit, events TO {MODULES};
    GRANT USAGE ON SCHEMA kit, events TO core_relay;

    CREATE TABLE kit.idempotency (
      user_id      uuid        NOT NULL,
      key          text        NOT NULL,
      request_hash text        NOT NULL,
      response     jsonb,
      created_at   timestamptz NOT NULL DEFAULT now(),
      PRIMARY KEY (user_id, key)
    );
    CREATE INDEX ON kit.idempotency (created_at);
    ALTER TABLE kit.idempotency ENABLE ROW LEVEL SECURITY;
    ALTER TABLE kit.idempotency FORCE  ROW LEVEL SECURITY;
    CREATE POLICY own_keys ON kit.idempotency TO {MODULES}
      USING      (user_id = current_setting('app.user_id')::uuid)
      WITH CHECK (user_id = current_setting('app.user_id')::uuid);
    CREATE POLICY cleanup ON kit.idempotency TO core_relay USING (true);
    GRANT SELECT, INSERT, UPDATE ON kit.idempotency TO {MODULES};
    GRANT SELECT, DELETE ON kit.idempotency TO core_relay;

    -- Written by modules in the same transaction as the change
    CREATE TABLE events.outbox (
      id           uuid        PRIMARY KEY DEFAULT uuidv7(),
      org_id       uuid        NOT NULL,
      topic        text        NOT NULL,
      message_key  text        NOT NULL,
      payload      jsonb       NOT NULL,
      created_at   timestamptz NOT NULL DEFAULT now(),
      published_at timestamptz
    );
    CREATE INDEX outbox_unpublished ON events.outbox (id) WHERE published_at IS NULL;
    CREATE INDEX outbox_published ON events.outbox (published_at) WHERE published_at IS NOT NULL;
    ALTER TABLE events.outbox ENABLE ROW LEVEL SECURITY;
    ALTER TABLE events.outbox FORCE  ROW LEVEL SECURITY;
    CREATE POLICY write_own_org ON events.outbox FOR INSERT TO {MODULES}
      WITH CHECK (org_id = current_setting('app.org_id')::uuid);
    CREATE POLICY relay ON events.outbox TO core_relay USING (true);
    GRANT INSERT ON events.outbox TO {MODULES};
    GRANT SELECT, UPDATE (published_at), DELETE ON events.outbox TO core_relay;

    -- The one row the relay locks: it makes positions gap-free and allows a single writer
    CREATE TABLE events.log_head (
      only_row boolean PRIMARY KEY DEFAULT true CHECK (only_row),
      position bigint  NOT NULL
    );
    INSERT INTO events.log_head (position) VALUES (0);
    GRANT SELECT, UPDATE ON events.log_head TO core_relay;

    CREATE TABLE events.event_log (
      position     bigint      PRIMARY KEY,
      event_id     uuid        NOT NULL UNIQUE,
      org_id       uuid        NOT NULL,
      topic        text        NOT NULL,
      message_key  text        NOT NULL,
      key_seq      bigint      NOT NULL,
      envelope     jsonb       NOT NULL,
      published_at timestamptz NOT NULL DEFAULT now()
    );
    CREATE INDEX ON events.event_log (published_at);
    GRANT SELECT, INSERT, DELETE ON events.event_log TO core_relay;

    -- The latest event number for each project, so a screen can tell it missed one
    CREATE TABLE events.key_head (
      org_id      uuid   NOT NULL,
      message_key text   NOT NULL,
      seq         bigint NOT NULL,
      PRIMARY KEY (org_id, message_key)
    );
    ALTER TABLE events.key_head ENABLE ROW LEVEL SECURITY;
    ALTER TABLE events.key_head FORCE  ROW LEVEL SECURITY;
    CREATE POLICY read_own_org ON events.key_head FOR SELECT TO {MODULES}
      USING (org_id = current_setting('app.org_id')::uuid);
    CREATE POLICY relay ON events.key_head TO core_relay USING (true) WITH CHECK (true);
    GRANT SELECT ON events.key_head TO {MODULES};
    GRANT SELECT, INSERT, UPDATE ON events.key_head TO core_relay;

    CREATE TABLE events.reader_position (
      reader     text        PRIMARY KEY,
      position   bigint      NOT NULL DEFAULT 0,
      updated_at timestamptz NOT NULL DEFAULT now()
    );
    GRANT SELECT, INSERT, UPDATE ON events.reader_position TO core_relay;

    -- Written in the same transaction as a reader's effect, so a repeat changes nothing
    CREATE TABLE events.handled (
      reader     text        NOT NULL,
      event_id   uuid        NOT NULL,
      handled_at timestamptz NOT NULL DEFAULT now(),
      PRIMARY KEY (reader, event_id)
    );
    CREATE INDEX ON events.handled (handled_at);
    GRANT SELECT, INSERT ON events.handled TO {MODULES};
    GRANT SELECT, DELETE ON events.handled TO core_relay;

    CREATE TABLE events.held (
      reader      text        NOT NULL,
      event_id    uuid        NOT NULL,
      envelope    jsonb       NOT NULL,
      error       text        NOT NULL,
      held_at     timestamptz NOT NULL DEFAULT now(),
      replayed_at timestamptz,
      PRIMARY KEY (reader, event_id)
    );
    GRANT SELECT, INSERT, UPDATE ON events.held TO core_relay;
    """)


def downgrade() -> None:
    raise NotImplementedError("Migrations only move forward; restore from backup instead")
