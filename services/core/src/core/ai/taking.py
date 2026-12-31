"""What AI gives to a whole export."""

from core.kit.db import Module
from core.kit.taking import Table, Taking

TAKING = Taking(
    Module.AI,
    (
        Table("ai_connections", "The models that were connected", "ai.connection t",
              ("id", "speaks", "address=CASE WHEN t.box IS NULL THEN t.address END", "box",
               "model", "added_by", "added_at"), people=("added_by",)),
    ),
    {
        "setting": "Whether AI is on. The audit log says who switched it, and when",
        "connection.sealed_key": "A secret",
        "probe": "What we found out about a model. It is tested again each night",
        "stop": "Our own switch for AI, the same for everyone",
    },
)  # fmt: skip
