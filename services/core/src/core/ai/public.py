"""What other parts may use from the AI module."""

from uuid import UUID

from core.ai import setting
from core.ai.gate import is_on, is_open
from core.ai.happenings import RUN_CHANGED
from core.ai.taking import TAKING
from core.kit.db import Module
from core.kit.mine import Mine, mine
from core.kit.runtime import Runtime

__all__ = ["RUN_CHANGED", "TAKING", "about_person", "is_on", "is_open", "switched_on"]


async def switched_on(run: Runtime, org_id: UUID) -> bool:
    """What its administrators chose, whether or not AI may run there."""
    async with run.db.transaction(Module.AI, org_id=org_id) as tx:
        return (await setting.read(tx)).on


async def about_person(run: Runtime, org_id: UUID, user_id: UUID) -> Mine:
    """For their own copy."""
    return await mine(run, Module.AI, org_id, user_id, _MINE)


_MINE = {
    "asked_of_ai": (
        "SELECT feature, project_id, asked_at, ended_at, how FROM ai.run"
        " WHERE org_id = :org AND asker_id = :who ORDER BY asked_at"
    ),
}
