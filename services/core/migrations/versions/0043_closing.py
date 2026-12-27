"""An owner closes the organization. After 30 days everything of it is deleted."""

from alembic import op

revision = "0043"
down_revision = "0042"
branch_labels = None
depends_on = None

ORG = "nullif(current_setting('app.org_id', true), '')::uuid"
# The log of who did what stays for a while longer: see platform.closure
AUDIT = ("platform.audit_event", "platform.audit_head")


def upgrade() -> None:
    op.execute(f"""
    ALTER TABLE identity.organization
      DROP CONSTRAINT organization_status_check,
      ADD CONSTRAINT organization_status_check
        CHECK (status IN ('held', 'active', 'suspended', 'closing', 'closed')),
      -- From then on it cannot be taken back, and is deleted
      ADD COLUMN closes_at     timestamptz,
      ADD COLUMN closing_by    uuid,
      -- Its owners were reminded
      ADD COLUMN closing_told  boolean NOT NULL DEFAULT false,
      ADD CONSTRAINT closes_some_time
        CHECK (closes_at IS NOT NULL OR status NOT IN ('closing', 'closed')) NOT VALID;
    -- Those we refused, which nobody could ever open. Row security holds for the owner of the table
    -- too, who would find none of them
    ALTER TABLE identity.organization NO FORCE ROW LEVEL SECURITY;
    UPDATE identity.organization SET closes_at = now() + interval '30 days'
      WHERE status = 'closed';
    ALTER TABLE identity.organization FORCE ROW LEVEL SECURITY;
    ALTER TABLE identity.organization VALIDATE CONSTRAINT closes_some_time;
    GRANT SELECT (closes_at, closing_told) ON identity.organization TO core_relay;
    GRANT SELECT (closes_at) ON identity.organization TO core_operator;

    -- What is left to say about an organization that is gone. Names nobody
    CREATE TABLE platform.closure (
      organization uuid        PRIMARY KEY,
      erased_at    timestamptz NOT NULL DEFAULT now(),
      -- How many rows of each table, and how many files
      rows         jsonb       NOT NULL,
      files        integer     NOT NULL,
      -- When its audit log goes too
      audit_until  timestamptz NOT NULL,
      audit_gone   timestamptz
    );
    GRANT SELECT, INSERT, UPDATE (audit_gone) ON platform.closure TO module_platform;
    GRANT SELECT ON platform.closure TO core_relay, core_operator;

    -- Whether the organization of this transaction may be erased. The database decides, so that no
    -- mistake in a program can delete one that is still in use
    CREATE FUNCTION identity.may_be_erased() RETURNS boolean
      LANGUAGE sql STABLE SECURITY DEFINER SET search_path = ''
      AS $$ SELECT EXISTS (SELECT 1 FROM identity.organization
                           WHERE id = {ORG} AND status = 'closed' AND closes_at <= now()) $$;
    CREATE FUNCTION platform.audit_may_be_erased() RETURNS boolean
      LANGUAGE sql STABLE SECURITY DEFINER SET search_path = ''
      AS $$ SELECT EXISTS (SELECT 1 FROM platform.closure
                           WHERE organization = {ORG} AND audit_until <= now()) $$;

    -- Audit records still never change, and go only when their time is over
    CREATE OR REPLACE FUNCTION platform.refuse_change() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      IF TG_OP = 'DELETE' AND current_user = 'core_eraser' AND platform.audit_may_be_erased() THEN
        RETURN OLD;
      END IF;
      RAISE EXCEPTION 'audit records cannot be changed';
    END $$;

    -- Lets the eraser at a table. Each new table with an `org_id` calls it
    CREATE FUNCTION kit.erasable(t regclass, org text DEFAULT 'org_id',
                                 rule text DEFAULT 'identity.may_be_erased()') RETURNS void
      LANGUAGE plpgsql AS $$
    BEGIN
      EXECUTE format('GRANT SELECT (%I), DELETE ON %s TO core_eraser', org, t);
      EXECUTE format($f$CREATE POLICY eraser ON %s TO core_eraser USING (%I = {ORG})$f$, t, org);
      -- Other rules of a table may be for every role, and rules add up. This one takes away
      EXECUTE format('CREATE POLICY only_closed ON %s AS RESTRICTIVE TO core_eraser'
                     ' USING ((SELECT %s))', t, rule);
    END $$;
    -- What someone may see of their own was for every role, and reads what only identity may read
    ALTER POLICY own     ON identity.organization TO module_identity;
    ALTER POLICY offered ON identity.organization TO module_identity;
    ALTER POLICY mine    ON identity.invitation   TO module_identity;
    ALTER POLICY mine    ON identity.domain       TO module_identity;

    -- Only the relay reads this one, for all organizations. The eraser has to be held back here too
    ALTER TABLE events.event_log ENABLE ROW LEVEL SECURITY;
    ALTER TABLE events.event_log FORCE  ROW LEVEL SECURITY;
    CREATE POLICY relay ON events.event_log TO core_relay USING (true) WITH CHECK (true);

    DO $$
    DECLARE s text; t regclass;
    BEGIN
      FOREACH s IN ARRAY ARRAY['events', 'identity', 'work', 'time_budget', 'collaboration',
                               'file', 'notification', 'platform'] LOOP
        EXECUTE format('GRANT USAGE ON SCHEMA %I TO core_eraser', s);
      END LOOP;
      FOR t IN
        SELECT c.oid::regclass FROM pg_class c JOIN pg_attribute a ON a.attrelid = c.oid
        WHERE c.relkind IN ('r', 'p') AND NOT c.relispartition AND a.attname = 'org_id'
          AND NOT a.attisdropped AND c.relrowsecurity
          AND c.oid <> ALL (ARRAY['{AUDIT[0]}', '{AUDIT[1]}']::regclass[])
      LOOP
        PERFORM kit.erasable(t);
      END LOOP;
      PERFORM kit.erasable('identity.organization', 'id');
      PERFORM kit.erasable('{AUDIT[0]}', 'org_id', 'platform.audit_may_be_erased()');
      PERFORM kit.erasable('{AUDIT[1]}', 'org_id', 'platform.audit_may_be_erased()');
    END $$;
    """)


def downgrade() -> None:
    raise NotImplementedError("Migrations only move forward; restore from backup instead")
