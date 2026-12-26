"""What other parts may use from the work module."""

from uuid import UUID

from core.kit.db import Module
from core.kit.events import Envelope
from core.kit.runtime import Runtime
from core.work import projects
from core.work.happenings import MEMBERS_CHANGED, PROJECT_CHANGED


async def last_event_number(run: Runtime, org_id: UUID, project_id: UUID) -> int | None:
    """None when the organization has no such project."""
    async with run.db.transaction(Module.WORK, org_id=org_id) as tx:
        if await projects.get(tx, project_id) is None:
            return None
        return await projects.last_event_number(tx, project_id)


def project_ends_access(event: Envelope) -> str | None:
    """The project that may just have closed to someone."""
    closed = event.type == PROJECT_CHANGED.name and "visibility" in event.data.get("changed", ())
    return event.subject if closed or event.type == MEMBERS_CHANGED.name else None
