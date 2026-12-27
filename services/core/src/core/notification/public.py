"""What other parts may use from the notification module."""

from uuid import UUID

from core.kit.db import Module
from core.kit.mine import Mine, mine
from core.kit.runtime import Runtime
from core.notification.happenings import NOTICES_CHANGED
from core.notification.taking import TAKING

__all__ = [
    "NOTICES_CHANGED",
    "TAKING",
    "about_person",
]


async def about_person(run: Runtime, org_id: UUID, user_id: UUID) -> Mine:
    """For their own copy."""
    return await mine(run, Module.NOTIFICATION, org_id, user_id, _MINE)


_MINE = {
    "notification_times": (
        "SELECT zone, quiet_from, quiet_to, digest_at, remind_at FROM notification.person"
        " WHERE org_id = :org AND user_id = :who"
    ),
    "notification_choices": (
        "SELECT project_id, kinds FROM notification.choice WHERE org_id = :org AND user_id = :who"
        " ORDER BY project_id"
    ),
    "notifications": (
        "SELECT kind, project_id, first_at, last_at, read_at FROM notification.notice"
        " WHERE org_id = :org AND user_id = :who ORDER BY last_at"
    ),
}
