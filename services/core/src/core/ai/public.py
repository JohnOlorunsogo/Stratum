"""What other parts may use from the AI module."""

from uuid import UUID

from core.ai import runs, setting
from core.ai.gate import is_on, is_open
from core.ai.happenings import RUN_CHANGED
from core.ai.offer import FEATURES
from core.ai.taking import TAKING
from core.kit.db import Module
from core.kit.mine import Mine, mine
from core.kit.runtime import Runtime

__all__ = [
    "RUN_CHANGED", "TAKING", "about_person", "helps_in", "is_on", "is_open", "switched_on",
]  # fmt: skip


async def helps_in(run: Runtime, org_id: UUID) -> bool:
    """Whether people there can ask anything of it now: it is on, and the model that was chosen can
    do enough. If not, screens say nothing of AI."""
    if not await is_on(run, org_id):
        return False
    async with run.db.transaction(Module.AI, org_id=org_id) as tx:
        for feature in FEATURES.values():
            if await runs.model_for(tx, feature):
                return True
    return False


async def switched_on(run: Runtime, org_id: UUID) -> bool:
    """What its administrators chose, whether or not AI may run there."""
    async with run.db.transaction(Module.AI, org_id=org_id) as tx:
        return (await setting.read(tx)).on


async def about_person(run: Runtime, org_id: UUID, user_id: UUID) -> Mine:
    """For their own copy."""
    return await mine(run, Module.AI, org_id, user_id, _MINE)


_MINE = {
    "asked_of_ai": (
        "SELECT r.feature, r.project_id, r.asked_at, r.ended_at, r.how, p.state AS proposal,"
        "       p.settled_at, p.reason FROM ai.run r LEFT JOIN ai.proposal p"
        "   ON p.org_id = r.org_id AND p.run_id = r.id"
        " WHERE r.org_id = :org AND r.asker_id = :who ORDER BY r.asked_at"
    ),
}
