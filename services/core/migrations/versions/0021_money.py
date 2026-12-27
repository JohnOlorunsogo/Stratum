"""Rate cards, budgets, expenses and billing exports."""

from alembic import op

revision = "0021"
down_revision = "0020"
branch_labels = None
depends_on = None

TABLES = (
    "job_role", "person_role", "rate_card", "rate", "budget", "budget_threshold", "expense",
    "billing_export", "billing_line",
)  # fmt: skip


def upgrade() -> None:
    op.execute("""
    -- What someone is, such as a senior designer. Project roles say what they may do instead
    CREATE TABLE time_budget.job_role (
      org_id     uuid        NOT NULL,
      id         uuid        NOT NULL DEFAULT uuidv7(),
      cell       smallint    NOT NULL DEFAULT 1,
      name       text        NOT NULL CHECK (length(name) BETWEEN 1 AND 100),
      version    bigint      NOT NULL DEFAULT 1,
      PRIMARY KEY (org_id, id)
    );
    CREATE UNIQUE INDEX job_role_name ON time_budget.job_role (org_id, lower(name));
    CREATE TABLE time_budget.person_role (
      org_id     uuid     NOT NULL,
      user_id    uuid     NOT NULL,
      valid_from date     NOT NULL,
      cell       smallint NOT NULL DEFAULT 1,
      role_id    uuid     NOT NULL,
      PRIMARY KEY (org_id, user_id, valid_from),
      FOREIGN KEY (org_id, role_id) REFERENCES time_budget.job_role (org_id, id)
    );
    CREATE INDEX person_role_by_role ON time_budget.person_role (org_id, role_id);

    -- For one project, for one client, or for everything else in its currency
    CREATE TABLE time_budget.rate_card (
      org_id     uuid        NOT NULL,
      id         uuid        NOT NULL DEFAULT uuidv7(),
      cell       smallint    NOT NULL DEFAULT 1,
      client_id  uuid,
      project_id uuid,
      currency   text        NOT NULL CHECK (currency ~ '^[A-Z]{3}$'),
      version    bigint      NOT NULL DEFAULT 1,
      created_by uuid        NOT NULL,
      created_at timestamptz NOT NULL DEFAULT now(),
      PRIMARY KEY (org_id, id),
      CHECK (client_id IS NULL OR project_id IS NULL)
    );
    CREATE UNIQUE INDEX card_of_project ON time_budget.rate_card (org_id, project_id)
      WHERE project_id IS NOT NULL;
    CREATE UNIQUE INDEX card_of_client ON time_budget.rate_card (org_id, client_id)
      WHERE client_id IS NOT NULL;
    CREATE UNIQUE INDEX card_of_all ON time_budget.rate_card (org_id, currency)
      WHERE client_id IS NULL AND project_id IS NULL;
    CREATE TABLE time_budget.rate (
      org_id       uuid     NOT NULL,
      id           uuid     NOT NULL DEFAULT uuidv7(),
      cell         smallint NOT NULL DEFAULT 1,
      card_id      uuid     NOT NULL,
      -- Of one person, of a job role, or of everyone else
      user_id      uuid,
      role_id      uuid,
      amount_minor bigint   NOT NULL CHECK (amount_minor BETWEEN 0 AND 1000000000),
      valid_from   date     NOT NULL,
      PRIMARY KEY (org_id, id),
      CHECK (user_id IS NULL OR role_id IS NULL),
      UNIQUE NULLS NOT DISTINCT (org_id, card_id, user_id, role_id, valid_from),
      FOREIGN KEY (org_id, card_id) REFERENCES time_budget.rate_card (org_id, id)
        ON DELETE CASCADE,
      FOREIGN KEY (org_id, role_id) REFERENCES time_budget.job_role (org_id, id)
    );
    CREATE INDEX rate_by_role ON time_budget.rate (org_id, role_id) WHERE role_id IS NOT NULL;

    -- What an hour cost on a day. The first card that says anything about the person wins, then
    -- the person's own rate over their role's, then the newest that had begun
    CREATE FUNCTION time_budget.rate_for(org uuid, cards uuid[], who uuid, on_day date)
    RETURNS bigint LANGUAGE sql STABLE AS $$
      SELECT r.amount_minor FROM time_budget.rate r
      WHERE r.org_id = org AND r.card_id = ANY(cards) AND r.valid_from <= on_day
        AND CASE WHEN r.user_id IS NOT NULL THEN r.user_id = who
                 WHEN r.role_id IS NOT NULL THEN r.role_id = (
                   SELECT p.role_id FROM time_budget.person_role p
                   WHERE p.org_id = org AND p.user_id = who AND p.valid_from <= on_day
                   ORDER BY p.valid_from DESC LIMIT 1)
                 ELSE true END
      ORDER BY array_position(cards, r.card_id), r.user_id IS NULL, r.role_id IS NULL,
               r.valid_from DESC
      LIMIT 1
    $$;

    -- Kept from the moment of approval, so later rates change nothing that is approved
    ALTER TABLE time_budget.time_entry
      ADD COLUMN rate_minor bigint,
      ADD COLUMN currency   text,
      ADD CHECK ((rate_minor IS NULL) = (currency IS NULL)),
      ADD CHECK (rate_minor IS NULL OR state = 'approved');

    CREATE TABLE time_budget.budget (
      org_id       uuid        NOT NULL,
      project_id   uuid        NOT NULL,
      cell         smallint    NOT NULL DEFAULT 1,
      kind         text        NOT NULL CHECK (
                                 kind IN ('fixed_price', 'time_and_materials', 'non_billable')),
      currency     text        NOT NULL CHECK (currency ~ '^[A-Z]{3}$'),
      -- One of the two, or neither while nothing is agreed
      amount_minor bigint      CHECK (amount_minor BETWEEN 1 AND 1000000000000000),
      seconds      bigint      CHECK (seconds BETWEEN 1 AND 36000000000),
      version      bigint      NOT NULL DEFAULT 1,
      PRIMARY KEY (org_id, project_id),
      CHECK (amount_minor IS NULL OR seconds IS NULL)
    );
    CREATE TABLE time_budget.budget_threshold (
      org_id     uuid        NOT NULL,
      project_id uuid        NOT NULL,
      percent    integer     NOT NULL CHECK (percent BETWEEN 1 AND 500),
      cell       smallint    NOT NULL DEFAULT 1,
      -- Since when the use is past it. Empty again once it falls back
      reached_at timestamptz,
      PRIMARY KEY (org_id, project_id, percent),
      FOREIGN KEY (org_id, project_id) REFERENCES time_budget.budget (org_id, project_id)
        ON DELETE CASCADE
    );

    CREATE TABLE time_budget.expense (
      org_id       uuid        NOT NULL,
      id           uuid        NOT NULL DEFAULT uuidv7(),
      cell         smallint    NOT NULL DEFAULT 1,
      project_id   uuid        NOT NULL,
      user_id      uuid        NOT NULL,
      spent_on     date        NOT NULL,
      description  text        NOT NULL CHECK (length(description) BETWEEN 1 AND 500),
      amount_minor bigint      NOT NULL CHECK (amount_minor BETWEEN 1 AND 1000000000000),
      currency     text        NOT NULL CHECK (currency ~ '^[A-Z]{3}$'),
      billable     boolean     NOT NULL,
      approved_by  uuid,
      approved_at  timestamptz,
      version      bigint      NOT NULL DEFAULT 1,
      created_at   timestamptz NOT NULL DEFAULT now(),
      PRIMARY KEY (org_id, id),
      CHECK ((approved_by IS NULL) = (approved_at IS NULL))
    );
    CREATE INDEX expense_by_project ON time_budget.expense (org_id, project_id, spent_on, id);

    CREATE TABLE time_budget.billing_export (
      org_id       uuid        NOT NULL,
      id           uuid        NOT NULL DEFAULT uuidv7(),
      cell         smallint    NOT NULL DEFAULT 1,
      through_on   date        NOT NULL,
      created_by   uuid        NOT NULL,
      created_at   timestamptz NOT NULL DEFAULT now(),
      cancelled_by uuid,
      cancelled_at timestamptz,
      PRIMARY KEY (org_id, id),
      CHECK ((cancelled_by IS NULL) = (cancelled_at IS NULL))
    );
    -- Everything as it was billed, names of clients and people aside
    CREATE TABLE time_budget.billing_line (
      org_id       uuid     NOT NULL,
      id           uuid     NOT NULL DEFAULT uuidv7(),
      cell         smallint NOT NULL DEFAULT 1,
      export_id    uuid     NOT NULL,
      project_id   uuid     NOT NULL,
      client_id    uuid,
      entry_id     uuid,
      expense_id   uuid,
      user_id      uuid     NOT NULL,
      on_day       date     NOT NULL,
      -- Hours only. No rate for a fixed price, where hours are not what is paid
      seconds      integer,
      rate_minor   bigint,
      amount_minor bigint   NOT NULL,
      currency     text     NOT NULL,
      -- False once the export is cancelled, which frees what it held for another
      live         boolean  NOT NULL DEFAULT true,
      PRIMARY KEY (org_id, id),
      CHECK ((entry_id IS NULL) <> (expense_id IS NULL)),
      CHECK ((entry_id IS NULL) = (seconds IS NULL)),
      FOREIGN KEY (org_id, export_id) REFERENCES time_budget.billing_export (org_id, id),
      FOREIGN KEY (org_id, entry_id) REFERENCES time_budget.time_entry (org_id, id),
      FOREIGN KEY (org_id, expense_id) REFERENCES time_budget.expense (org_id, id)
    );
    -- Nothing is billed twice, whatever the code does
    CREATE UNIQUE INDEX billed_entry ON time_budget.billing_line (org_id, entry_id)
      WHERE live AND entry_id IS NOT NULL;
    CREATE UNIQUE INDEX billed_expense ON time_budget.billing_line (org_id, expense_id)
      WHERE live AND expense_id IS NOT NULL;
    CREATE INDEX line_by_export ON time_budget.billing_line (org_id, export_id);
    CREATE INDEX line_by_project ON time_budget.billing_line (org_id, project_id);
    """)
    for table in TABLES:
        op.execute(f"""
        ALTER TABLE time_budget.{table} ENABLE ROW LEVEL SECURITY;
        ALTER TABLE time_budget.{table} FORCE  ROW LEVEL SECURITY;
        CREATE POLICY org ON time_budget.{table} TO module_time_budget
          USING      (org_id = current_setting('app.org_id')::uuid)
          WITH CHECK (org_id = current_setting('app.org_id')::uuid);
        """)


def downgrade() -> None:
    raise NotImplementedError("Migrations only move forward; restore from backup instead")
