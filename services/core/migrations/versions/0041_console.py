"""The operator console: who runs the platform, what they did, and when a customer let them look."""

from alembic import op

revision = "0041"
down_revision = "0040"
branch_labels = None
depends_on = None

ORG = "nullif(current_setting('app.org_id', true), '')::uuid"


def upgrade() -> None:
    op.execute(f"""
    -- Only the console signs in as core_operator. The public API cannot read or write any of this,
    -- so whoever gets hold of it is still no operator
    CREATE SCHEMA operator;
    GRANT USAGE ON SCHEMA operator TO core_operator;

    CREATE TABLE operator.staff (
      id         uuid        PRIMARY KEY,
      name       text        NOT NULL CHECK (length(name) BETWEEN 1 AND 200),
      email      text        NOT NULL,
      created_at timestamptz NOT NULL DEFAULT now(),
      ended_at   timestamptz
    );
    CREATE UNIQUE INDEX one_of_each ON operator.staff (lower(email)) WHERE ended_at IS NULL;
    CREATE TABLE operator.key (
      id           uuid        PRIMARY KEY,
      staff_id     uuid        NOT NULL REFERENCES operator.staff (id),
      external_id  text        NOT NULL UNIQUE,
      public_key   bytea       NOT NULL,
      sign_count   bigint      NOT NULL,
      created_at   timestamptz NOT NULL DEFAULT now(),
      last_used_at timestamptz,
      ended_at     timestamptz
    );
    -- An invitation, or a sign-in under way. The token itself is not kept
    CREATE TABLE operator.step (
      token_hash bytea       PRIMARY KEY,
      kind       text        NOT NULL CHECK (kind IN ('invitation', 'enrol', 'sign_in')),
      staff_id   uuid        REFERENCES operator.staff (id),
      challenge  text,
      expires_at timestamptz NOT NULL,
      used_at    timestamptz
    );
    CREATE TABLE operator.session (
      token_hash bytea       PRIMARY KEY,
      staff_id   uuid        NOT NULL REFERENCES operator.staff (id),
      started_at timestamptz NOT NULL DEFAULT now(),
      expires_at timestamptz NOT NULL,
      ended_at   timestamptz,
      ip         text
    );
    GRANT SELECT, INSERT ON operator.staff, operator.key, operator.step, operator.session
      TO core_operator;
    GRANT UPDATE (ended_at) ON operator.staff, operator.key, operator.session TO core_operator;
    GRANT UPDATE (sign_count, last_used_at) ON operator.key TO core_operator;
    GRANT UPDATE (used_at) ON operator.step TO core_operator;

    -- Written before the thing itself is done. Nobody can change or remove a line
    CREATE TABLE operator.action (
      id        uuid        PRIMARY KEY,
      at        timestamptz NOT NULL DEFAULT now(),
      staff_id  uuid        REFERENCES operator.staff (id),
      action    text        NOT NULL,
      about_org uuid,
      reason    text,
      detail    jsonb       NOT NULL DEFAULT '{{}}',
      ip        text
    );
    CREATE INDEX ON operator.action (about_org, id);
    GRANT SELECT, INSERT ON operator.action TO core_operator;

    -- What an operator sees of organizations without asking: names, sizes and owners
    GRANT USAGE ON SCHEMA identity TO core_operator;
    GRANT SELECT (id, name, status, held_reason, created_at, created_by, plan, ends_at, agreed,
                  sso_since, require_sso, require_second_factor, version)
      ON identity.organization TO core_operator;
    GRANT SELECT (org_id, user_id, role, ended_at) ON identity.membership TO core_operator;
    GRANT SELECT (id, name, email, deleted_at) ON identity.user_account TO core_operator;
    GRANT SELECT (org_id, name, verified_at) ON identity.domain TO core_operator;
    CREATE POLICY operator_reads ON identity.organization FOR SELECT TO core_operator USING (true);
    CREATE POLICY operator_reads ON identity.membership FOR SELECT TO core_operator USING (true);
    CREATE POLICY operator_reads ON identity.user_account FOR SELECT TO core_operator USING (true);
    CREATE POLICY operator_reads ON identity.domain FOR SELECT TO core_operator USING (true);

    -- An owner lets support look, for a while
    CREATE TABLE platform.support_access (
      org_id     uuid        NOT NULL,
      id         uuid        NOT NULL,
      cell       smallint    NOT NULL DEFAULT 1,
      allowed_by uuid        NOT NULL,
      allowed_at timestamptz NOT NULL DEFAULT now(),
      ends_at    timestamptz NOT NULL CHECK (ends_at <= allowed_at + interval '24 hours'),
      ended_at   timestamptz,
      ended_by   uuid,
      PRIMARY KEY (org_id, id)
    );
    CREATE UNIQUE INDEX one_open ON platform.support_access (org_id) WHERE ended_at IS NULL;
    ALTER TABLE platform.support_access ENABLE ROW LEVEL SECURITY;
    ALTER TABLE platform.support_access FORCE  ROW LEVEL SECURITY;
    CREATE POLICY org ON platform.support_access TO module_platform
      USING (org_id = {ORG}) WITH CHECK (org_id = {ORG});
    GRANT SELECT, INSERT, UPDATE (ended_at, ended_by) ON platform.support_access
      TO module_platform;

    -- Whether each part of Background still works, and since when it does not
    CREATE TABLE events.job (
      name      text        PRIMARY KEY,
      idle_secs real        NOT NULL,
      ran_at    timestamptz,
      failed_at timestamptz,
      error     text
    );
    GRANT SELECT, INSERT, UPDATE, DELETE ON events.job TO core_relay;
    GRANT DELETE ON events.held TO core_relay;
    -- Its health. What a held event says stays out: the reason can quote what someone wrote
    GRANT USAGE ON SCHEMA events, platform TO core_operator;
    GRANT SELECT ON events.job, events.reader_position, events.log_head TO core_operator;
    GRANT SELECT (reader, event_id, replayed_at) ON events.held TO core_operator;
    GRANT SELECT ON platform.audit_check TO core_operator;
    """)


def downgrade() -> None:
    raise NotImplementedError("Migrations only move forward; restore from backup instead")
