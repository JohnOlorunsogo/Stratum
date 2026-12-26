"""What other parts may use from the work module."""

from uuid import UUID

from core.kit.db import Module
from core.kit.runtime import Runtime
from core.work import service


async def last_event_number(run: Runtime, org_id: UUID, project_id: UUID) -> int | None:
    """None when the organization has no such project."""
    async with run.db.transaction(Module.WORK, org_id=org_id) as tx:
        if await service.get_project(tx, project_id) is None:
            return None
        return await service.last_event_number(tx, project_id)
