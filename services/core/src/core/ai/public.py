"""What other parts may use from the AI module."""

from uuid import UUID

from core.ai import setting
from core.ai.gate import is_on, is_open
from core.ai.taking import TAKING
from core.kit.db import Module
from core.kit.runtime import Runtime

__all__ = ["TAKING", "is_on", "is_open", "switched_on"]


async def switched_on(run: Runtime, org_id: UUID) -> bool:
    """What its administrators chose, whether or not AI may run there."""
    async with run.db.transaction(Module.AI, org_id=org_id) as tx:
        return (await setting.read(tx)).on
