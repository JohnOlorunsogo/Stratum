"""What AI gives to a whole export."""

from core.kit.db import Module
from core.kit.taking import Table, Taking

TAKING = Taking(
    Module.AI,
    (
        Table("ai_connections", "The models that were connected", "ai.connection t",
              ("id", "speaks", "address=CASE WHEN t.box IS NULL THEN t.address END", "box",
               "model", "added_by", "added_at"), people=("added_by",)),
        Table("ai_requests", "What was asked of AI. After 30 days it no longer says by whom",
              "ai.run t", ("id", "feature", "project_id", "asker_id", "asked_at", "ended_at",
              "how", "why", "lookups"), people=("asker_id",)),
        Table("ai_proposals", "What AI proposed, and whether it was used. What a draft said is only"
              " for who asked. What they used of it is in the work itself", "ai.proposal t",
              ("id", "request_id=t.run_id", "made_at", "state", "settled_at", "reason")),
        Table("ai_usage", "What the models used, in tokens, by month", "ai.usage t",
              ("month", "feature", "calls", "read", "written"), key=("month", "feature")),
    ),
    {
        "setting": "Whether AI is on, and its limit. The audit log says who changed it, and when",
        "connection.used": "Which model is chosen. The audit log says who chose it, and when",
        "run.today": "What day it was where they asked from",
        "run.tokens_read": "Only by month, in ai_usage: use is never counted by person",
        "run.tokens_written": "Only by month, in ai_usage: use is never counted by person",
        "run.connection_id": "Our own note of which model answered",
        "run.next_try": "Our own list of work", "run.tries": "Our own list of work",
        "run.held_until": "Our own list of work",
        "step": "What went to a model and came back. Kept for 30 days to find mistakes",
        "proposal.draft": "Only for who asked, for 30 days",
        "proposal.facts": "What the draft rests on, as it was then. The work itself is here",
        "connection.sealed_key": "A secret",
        "probe": "What we found out about a model. It is tested again each night",
        "stop": "Our own switch for AI, the same for everyone",
    },
)  # fmt: skip
