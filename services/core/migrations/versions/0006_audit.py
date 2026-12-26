"""The audit log: written once, never changed, each record chained to the one before."""

from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
    CREATE SCHEMA platform;
    GRANT USAGE ON SCHEMA platform TO module_platform, core_relay;

    CREATE TABLE platform.audit_event (
      org_id      uuid        NOT NULL,
      seq         bigint      NOT NULL,
      event_id    uuid        NOT NULL,
      at          timestamptz NOT NULL,
      actor_id    uuid,
      action      text        NOT NULL,
      target_kind text        NOT NULL,
      target_id   uuid        NOT NULL,
      ip          text,
      device      text,
      detail      jsonb       NOT NULL,
      prev_hash   bytea       NOT NULL,
      hash        bytea       NOT NULL,
      PRIMARY KEY (org_id, seq),
      UNIQUE (org_id, event_id)
    );
    CREATE INDEX ON platform.audit_event (org_id, actor_id, seq);
    CREATE INDEX ON platform.audit_event (org_id, action, seq);
    CREATE INDEX ON platform.audit_event (org_id, at);

    -- The last link of each chain, so cutting records off the end is noticed too
    CREATE TABLE platform.audit_head (
      org_id uuid   PRIMARY KEY,
      seq    bigint NOT NULL,
      hash   bytea  NOT NULL
    );

    CREATE TABLE platform.audit_check (
      id         uuid        PRIMARY KEY DEFAULT uuidv7(),
      checked_at timestamptz NOT NULL DEFAULT now(),
      records    bigint      NOT NULL,
      broken     jsonb       NOT NULL
    );

    ALTER TABLE platform.audit_event ENABLE ROW LEVEL SECURITY;
    ALTER TABLE platform.audit_event FORCE  ROW LEVEL SECURITY;
    ALTER TABLE platform.audit_head  ENABLE ROW LEVEL SECURITY;
    ALTER TABLE platform.audit_head  FORCE  ROW LEVEL SECURITY;
    CREATE POLICY org ON platform.audit_event TO module_platform
      USING      (org_id = nullif(current_setting('app.org_id', true), '')::uuid)
      WITH CHECK (org_id = nullif(current_setting('app.org_id', true), '')::uuid);
    CREATE POLICY org ON platform.audit_head TO module_platform
      USING      (org_id = nullif(current_setting('app.org_id', true), '')::uuid)
      WITH CHECK (org_id = nullif(current_setting('app.org_id', true), '')::uuid);
    CREATE POLICY checker ON platform.audit_event FOR SELECT TO core_relay USING (true);
    CREATE POLICY checker ON platform.audit_head  FOR SELECT TO core_relay USING (true);

    -- No role that serves requests may change or delete a record
    GRANT SELECT, INSERT         ON platform.audit_event TO module_platform;
    GRANT SELECT, INSERT, UPDATE ON platform.audit_head  TO module_platform;
    GRANT SELECT ON platform.audit_event, platform.audit_head TO core_relay;
    GRANT SELECT, INSERT ON platform.audit_check TO core_relay;

    -- The owner of the table is stopped as well, short of removing this trigger
    CREATE FUNCTION platform.refuse_change() RETURNS trigger LANGUAGE plpgsql AS
      $$ BEGIN RAISE EXCEPTION 'audit records cannot be changed'; END $$;
    CREATE TRIGGER no_change BEFORE UPDATE OR DELETE ON platform.audit_event
      FOR EACH ROW EXECUTE FUNCTION platform.refuse_change();
    CREATE TRIGGER no_truncate BEFORE TRUNCATE ON platform.audit_event
      FOR EACH STATEMENT EXECUTE FUNCTION platform.refuse_change();
    """)


def downgrade() -> None:
    raise NotImplementedError("Migrations only move forward; restore from backup instead")
