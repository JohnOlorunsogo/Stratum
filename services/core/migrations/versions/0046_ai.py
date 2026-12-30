"""A place for AI: its schema and its rights. Its tables come with the parts that use them."""

from alembic import op

revision = "0046"
down_revision = "0045"
branch_labels = None
depends_on = None

MODULES = ", ".join(
    f"module_{m}"
    for m in (
        "identity", "work", "time_budget", "collaboration", "file", "notification", "platform",
        "ai",
    )
)  # fmt: skip


def upgrade() -> None:
    # The role comes from infra/compose/postgres/02-roles.sql, because only a superuser makes roles
    op.execute(f"""
    CREATE SCHEMA ai;
    GRANT USAGE ON SCHEMA ai TO module_ai, core_relay, core_eraser;
    ALTER DEFAULT PRIVILEGES IN SCHEMA ai
      GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO module_ai;

    -- What every module may do
    GRANT USAGE ON SCHEMA kit, events TO module_ai;
    GRANT SELECT, INSERT, UPDATE ON kit.idempotency TO module_ai;
    GRANT INSERT ON events.outbox TO module_ai;
    GRANT SELECT ON events.key_head TO module_ai;
    GRANT SELECT, INSERT ON events.handled TO module_ai;
    ALTER POLICY own_keys      ON kit.idempotency TO {MODULES};
    ALTER POLICY write_own_org ON events.outbox   TO {MODULES};
    ALTER POLICY read_own_org  ON events.key_head TO {MODULES};

    -- Two programs write down how they are, and each forgets only its own when it starts
    ALTER TABLE events.job ADD COLUMN process text NOT NULL DEFAULT 'background';
    """)


def downgrade() -> None:
    raise NotImplementedError("Migrations only move forward; restore from backup instead")
