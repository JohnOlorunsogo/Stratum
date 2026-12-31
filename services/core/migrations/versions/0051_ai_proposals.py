"""What AI proposes, and what people did with it."""

from alembic import op

revision = "0051"
down_revision = "0050"
branch_labels = None
depends_on = None

OURS = "org_id = nullif(current_setting('app.org_id', true), '')::uuid"


def upgrade() -> None:
    op.execute(f"""
    -- Also what our own checks said about an answer
    ALTER TABLE ai.step DROP CONSTRAINT step_kind_check;
    ALTER TABLE ai.step ADD CONSTRAINT step_kind_check
      CHECK (kind IN ('said', 'answered', 'checked', 'looked_up', 'failed'));

    -- Whose it is, and for which project, stands at its request
    CREATE TABLE ai.proposal (
      org_id     uuid        NOT NULL,
      id         uuid        NOT NULL,
      cell       smallint    NOT NULL DEFAULT 1,
      run_id     uuid        NOT NULL,
      made_at    timestamptz NOT NULL DEFAULT now(),
      state      text        NOT NULL DEFAULT 'open'
                             CHECK (state IN ('open', 'taken', 'refused', 'ended')),
      settled_at timestamptz,
      -- One of a few words. Never free text, so it can be counted and names nobody
      reason     text        CHECK (reason IN ('wrong', 'incomplete', 'wording', 'not_needed')),
      -- Gone some time after the request ended, or at once when it ends without an answer
      draft      jsonb,
      facts      jsonb,
      PRIMARY KEY (org_id, id),
      UNIQUE (org_id, run_id),
      FOREIGN KEY (org_id, run_id) REFERENCES ai.run (org_id, id) ON DELETE CASCADE,
      CHECK ((state = 'open') = (settled_at IS NULL)),
      CHECK (reason IS NULL OR state = 'refused'),
      CHECK ((draft IS NULL) = (facts IS NULL)),
      CHECK (state <> 'open' OR draft IS NOT NULL),
      CHECK (state <> 'ended' OR draft IS NULL)
    );
    ALTER TABLE ai.proposal ENABLE ROW LEVEL SECURITY;
    ALTER TABLE ai.proposal FORCE  ROW LEVEL SECURITY;
    CREATE POLICY org ON ai.proposal TO module_ai USING ({OURS}) WITH CHECK ({OURS});
    SELECT kit.erasable('ai.proposal');

    -- The job that forgets, over all organizations. It cannot read a draft
    GRANT SELECT (org_id, run_id, state, settled_at),
          UPDATE (state, settled_at, draft, facts) ON ai.proposal TO core_relay;
    CREATE POLICY job ON ai.proposal TO core_relay USING (true);
    """)


def downgrade() -> None:
    raise NotImplementedError("Migrations only move forward; restore from backup instead")
