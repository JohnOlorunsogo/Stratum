"""The models that an organization connects. Only its own are ever used."""

from alembic import op

revision = "0048"
down_revision = "0047"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
    -- Never changed, only added and removed: the key is meant for this address and no other
    CREATE TABLE ai.connection (
      org_id     uuid        NOT NULL,
      id         uuid        NOT NULL,
      cell       smallint    NOT NULL DEFAULT 1,
      speaks     text        NOT NULL CHECK (speaks IN ('anthropic', 'openai')),
      address    text        NOT NULL CHECK (length(address) <= 500),
      -- The name that whoever runs the server gave to a box on its own network
      box        text        CHECK (length(box) <= 100),
      model      text        NOT NULL CHECK (length(model) <= 200),
      sealed_key bytea,
      added_by   uuid        NOT NULL,
      added_at   timestamptz NOT NULL DEFAULT now(),
      PRIMARY KEY (org_id, id),
      -- Only a box on our own network may do without
      CHECK (box IS NOT NULL OR sealed_key IS NOT NULL)
    );
    ALTER TABLE ai.connection ENABLE ROW LEVEL SECURITY;
    ALTER TABLE ai.connection FORCE  ROW LEVEL SECURITY;
    CREATE POLICY org ON ai.connection TO module_ai
      USING      (org_id = nullif(current_setting('app.org_id', true), '')::uuid)
      WITH CHECK (org_id = nullif(current_setting('app.org_id', true), '')::uuid);
    -- A new secret key closes the same key again. Nothing else of a connection can change
    REVOKE UPDATE ON ai.connection FROM module_ai;
    GRANT UPDATE (sealed_key) ON ai.connection TO module_ai;
    -- To find them all when they are closed again
    GRANT SELECT (org_id, id) ON ai.connection TO core_relay;
    CREATE POLICY every_id ON ai.connection FOR SELECT TO core_relay USING (true);
    SELECT kit.erasable('ai.connection');
    """)


def downgrade() -> None:
    raise NotImplementedError("Migrations only move forward; restore from backup instead")
