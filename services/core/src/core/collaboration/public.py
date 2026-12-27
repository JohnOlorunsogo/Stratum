"""What other parts may use from the collaboration module."""

from uuid import UUID

from core.collaboration import comments
from core.collaboration.happenings import COMMENT_ADDED, COMMENT_CHANGED
from core.kit.db import Module
from core.kit.runtime import Runtime

__all__ = ["COMMENT_ADDED", "COMMENT_CHANGED", "thread_people"]


async def thread_people(run: Runtime, org_id: UUID, thread: UUID) -> set[UUID]:
    """Everyone who said something in it that still stands."""
    async with run.db.transaction(Module.COLLABORATION, org_id=org_id) as tx:
        return await comments.speakers(tx, thread)
