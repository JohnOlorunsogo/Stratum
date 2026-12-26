"""Clients with their contacts, what a project is about, and status updates."""

from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None

TABLES = ("client", "client_contact", "project_update")


def upgrade() -> None:
    op.execute("""
    -- This concerns every organization, so the owner of the tables steps around row security
    ALTER TABLE work.project        NO FORCE ROW LEVEL SECURITY;
    ALTER TABLE work.project_member NO FORCE ROW LEVEL SECURITY;

    CREATE TABLE work.client (
      org_id     uuid        NOT NULL,
      id         uuid        NOT NULL DEFAULT uuidv7(),
      cell       smallint    NOT NULL DEFAULT 1,
      name       text        NOT NULL CHECK (length(name) BETWEEN 1 AND 200),
      currency   text        NOT NULL CHECK (currency ~ '^[A-Z]{3}$'),
      version    bigint      NOT NULL DEFAULT 1,
      created_by uuid        NOT NULL,
      created_at timestamptz NOT NULL DEFAULT now(),
      PRIMARY KEY (org_id, id)
    );
    CREATE UNIQUE INDEX client_name ON work.client (org_id, lower(name));

    CREATE TABLE work.client_contact (
      org_id    uuid     NOT NULL,
      id        uuid     NOT NULL DEFAULT uuidv7(),
      cell      smallint NOT NULL DEFAULT 1,
      client_id uuid     NOT NULL,
      position  smallint NOT NULL,
      name      text     NOT NULL CHECK (length(name) BETWEEN 1 AND 200),
      email     text     CHECK (length(email) <= 254),
      phone     text     CHECK (length(phone) <= 40),
      PRIMARY KEY (org_id, id),
      FOREIGN KEY (org_id, client_id) REFERENCES work.client (org_id, id) ON DELETE CASCADE
    );
    CREATE INDEX contact_of_client ON work.client_contact (org_id, client_id, position);

    ALTER TABLE work.project
      ADD COLUMN client_id   uuid,
      ADD COLUMN lead_id     uuid,
      ADD COLUMN start_on    date,
      ADD COLUMN due_on      date,
      ADD COLUMN status      text NOT NULL DEFAULT 'active'
                 CHECK (status IN ('planned', 'active', 'on_hold', 'completed')),
      ADD COLUMN description text NOT NULL DEFAULT '' CHECK (length(description) <= 5000),
      -- What the newest status update says, for lists of projects
      ADD COLUMN health      text CHECK (health IN ('on_track', 'at_risk', 'off_track')),
      ADD CONSTRAINT project_client
        FOREIGN KEY (org_id, client_id) REFERENCES work.client (org_id, id),
      ADD CONSTRAINT project_dates_in_order
        CHECK (due_on IS NULL OR start_on IS NULL OR due_on >= start_on);
    CREATE INDEX project_of_client ON work.project (org_id, client_id);

    CREATE TABLE work.project_update (
      org_id     uuid        NOT NULL,
      id         uuid        NOT NULL DEFAULT uuidv7(),
      cell       smallint    NOT NULL DEFAULT 1,
      project_id uuid        NOT NULL,
      health     text        NOT NULL CHECK (health IN ('on_track', 'at_risk', 'off_track')),
      reason     text        NOT NULL CHECK (length(reason) BETWEEN 1 AND 2000),
      author_id  uuid        NOT NULL,
      at         timestamptz NOT NULL DEFAULT now(),
      PRIMARY KEY (org_id, id),
      FOREIGN KEY (org_id, project_id) REFERENCES work.project (org_id, id)
    );
    CREATE INDEX update_of_project ON work.project_update (org_id, project_id, at, id);
    -- What was said stays said. A new update follows it
    REVOKE UPDATE, DELETE ON work.project_update FROM module_work;
    """)
    for table in TABLES:
        op.execute(f"""
        ALTER TABLE work.{table} ENABLE ROW LEVEL SECURITY;
        ALTER TABLE work.{table} FORCE  ROW LEVEL SECURITY;
        CREATE POLICY org ON work.{table}
          USING      (org_id = current_setting('app.org_id')::uuid)
          WITH CHECK (org_id = current_setting('app.org_id')::uuid);
        """)
    op.execute("""
    -- Projects from before leads were named
    UPDATE work.project p SET lead_id = (
      SELECT m.principal_id FROM work.project_member m
      WHERE m.org_id = p.org_id AND m.project_id = p.id
        AND m.role = 'lead' AND m.principal_kind = 'user'
      ORDER BY m.created_at, m.principal_id LIMIT 1);
    ALTER TABLE work.project        FORCE ROW LEVEL SECURITY;
    ALTER TABLE work.project_member FORCE ROW LEVEL SECURITY;
    """)


def downgrade() -> None:
    raise NotImplementedError("Migrations only move forward; restore from backup instead")
