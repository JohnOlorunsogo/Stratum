"""Who is on a project and in which role."""

from uuid import UUID

from core.identity.public import MEMBER_ENDED
from core.kit import audit, events
from core.kit.authz import Authz
from core.kit.db import Module, Tx
from core.kit.events import Envelope, EventData, Reader
from core.work import grants
from core.work.base import org_of
from core.work.happenings import MEMBERS_CHANGED


async def add(tx: Tx, authz: Authz, *, project_id: UUID, user_id: UUID, role: str) -> None:
    await tx.run(
        "INSERT INTO work.project_member (org_id, project_id, principal_kind, principal_id, role)"
        " VALUES (:org, :project, 'user', :user, :role)"
        " ON CONFLICT (org_id, project_id, principal_kind, principal_id)"
        " DO UPDATE SET role = excluded.role",
        org=org_of(tx), project=project_id, user=user_id, role=role,
    )  # fmt: skip
    await changed(tx, project_id, person=str(user_id), role=role)
    await grants.sync_after_commit(tx, authz, project_id)


async def changed(tx: Tx, project_id: UUID, **facts: str) -> None:
    version: int = await tx.value(
        "UPDATE work.project SET version = version + 1 WHERE id = :id RETURNING version",
        id=project_id,
    )
    await events.emit(
        tx, MEMBERS_CHANGED, subject=project_id, key=project_id, data=EventData(version=version)
    )
    await audit.record(tx, "project.members_changed", target=project_id, kind="project", **facts)


class Leavers(Reader):
    """Leaving the organization ends every project role too. Otherwise someone invited back later
    would quietly have them all again."""

    name = "work.leavers"
    topics = ("identity.events",)
    module = Module.WORK

    async def handle(self, tx: Tx, event: Envelope) -> None:
        if event.type != MEMBER_ENDED.name:
            return
        # Not what they were given after coming back, if this runs late
        for row in await tx.all(
            "DELETE FROM work.project_member WHERE org_id = :org AND principal_kind = 'user'"
            " AND principal_id = :user AND created_at <= CAST(:at AS timestamptz)"
            " RETURNING project_id, role",
            org=org_of(tx), user=UUID(event.subject), at=event.time,
        ):  # fmt: skip
            await changed(
                tx, row.project_id, person=event.subject, role_before=row.role, role="none"
            )
