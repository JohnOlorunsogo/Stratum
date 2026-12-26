"""Keeps the permission engine equal to who is on each project."""

from uuid import UUID

from core.kit.authz import Authz, Grant
from core.kit.db import Module, Tx
from core.kit.events import Envelope, Reader
from core.work.happenings import MEMBERS_CHANGED, PROJECT_CHANGED, PROJECT_CREATED


async def _wanted_grants(tx: Tx, project_id: UUID) -> list[Grant]:
    obj = f"project:{project_id}"
    visibility = await tx.value(
        "SELECT visibility FROM work.project WHERE id = :p AND deleted_at IS NULL", p=project_id
    )
    if visibility is None:
        return []
    rows = await tx.all(
        "SELECT principal_kind, principal_id, role FROM work.project_member WHERE project_id = :p",
        p=project_id,
    )
    grants = [
        Grant(
            f"user:{r.principal_id}"
            if r.principal_kind == "user"
            else f"team:{r.principal_id}#member",
            r.role,
            obj,
        )
        for r in rows
    ]
    if visibility == "organization":
        grants.append(Grant(f"organization:{tx.org_id}#can_list_people", "open_to_org", obj))
    return grants


async def sync_after_commit(tx: Tx, authz: Authz, project_id: UUID) -> None:
    """So the person who made the change can act on it at once. The reader below repeats it."""
    wanted = await _wanted_grants(tx, project_id)
    tx.after_commit(lambda: authz.replace_grants(f"project:{project_id}", wanted))


def changes_access(event: Envelope) -> bool:
    if event.type == PROJECT_CHANGED.name:
        return not {"visibility", "deleted"}.isdisjoint(event.data.get("changed", ()))
    return event.type == MEMBERS_CHANGED.name


class ProjectGrants(Reader):
    """Keeps the permission engine equal to the project member table."""

    name = "work.project_grants"
    topics = ("work.events",)
    module = Module.WORK
    authz: Authz

    async def handle(self, tx: Tx, event: Envelope) -> None:
        if event.type == PROJECT_CREATED.name or changes_access(event):
            project_id = UUID(event.subject)
            await self.authz.replace_grants(
                f"project:{project_id}", await _wanted_grants(tx, project_id)
            )
