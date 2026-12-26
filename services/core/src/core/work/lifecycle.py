"""Archiving, deleting and restoring a project."""

from collections.abc import Collection
from datetime import datetime
from uuid import UUID

from pydantic import BaseModel

from core.kit import audit
from core.kit.authz import Authz
from core.kit.db import Tx
from core.kit.errors import not_found
from core.work import grants, touch
from core.work.base import org_of, read
from core.work.history import Changed

KEPT = "30 days"


class DeletedProject(BaseModel):
    id: UUID
    code: str
    name: str
    deleted_at: datetime


async def archive(tx: Tx, project_id: UUID, wanted: bool) -> None:
    """Archived, it can be read but not worked on. Call `members.lead` first."""
    if not await tx.run(
        "UPDATE work.project SET archived_at = CASE WHEN :wanted THEN now() END"
        " WHERE org_id = :org AND id = :p AND (archived_at IS NOT NULL) <> :wanted",
        org=org_of(tx), p=project_id, wanted=wanted,
    ):  # fmt: skip
        return
    change = Changed("archived", not wanted, wanted)
    await touch.project(tx, project_id, "archived", change, archived_too=True)
    await audit.record(
        tx, "project.archived" if wanted else "project.unarchived",
        target=project_id, kind="project",
    )  # fmt: skip


async def delete(tx: Tx, authz: Authz, project_id: UUID) -> None:
    """Nobody can open it any more. Call `members.lead` first."""
    await tx.run(
        "UPDATE work.project SET deleted_at = now(), deleted_by = :by"
        " WHERE org_id = :org AND id = :p",
        org=org_of(tx), p=project_id, by=tx.user_id,
    )  # fmt: skip
    await _moved(tx, authz, project_id, "deleted")


async def restore(tx: Tx, authz: Authz, project_id: UUID, teams: Collection[UUID] | None) -> None:
    """With the members it had. `teams` are those of a lead; None for an administrator, who may
    restore any project but gains no access to it."""
    if not await tx.run(
        f"UPDATE work.project p SET deleted_at = NULL, deleted_by = NULL WHERE {_RESTORABLE}"  # noqa: S608
        " AND p.id = :p",
        **_asker(tx, teams), p=project_id,
    ):  # fmt: skip
        raise not_found()
    await _moved(tx, authz, project_id, "restored")


async def _moved(tx: Tx, authz: Authz, project_id: UUID, how: str) -> None:
    gone = how == "deleted"
    change = Changed("deleted", not gone, gone)
    await touch.project(tx, project_id, "deleted", change, archived_too=True)
    await audit.record(
        tx, "project.deleted" if gone else "project.restored", target=project_id, kind="project"
    )
    await grants.sync_after_commit(tx, authz, project_id)


# The permission engine has forgotten a deleted project, so its member list decides
_RESTORABLE = (
    f"p.org_id = :org AND p.deleted_at > now() - interval '{KEPT}' AND (:any OR EXISTS ("
    "  SELECT FROM work.project_member m WHERE m.org_id = p.org_id AND m.project_id = p.id"
    "  AND m.role = 'lead' AND ((m.principal_kind = 'user' AND m.principal_id = :me)"
    "    OR (m.principal_kind = 'team' AND m.principal_id = ANY(:teams)))))"
)


def _asker(tx: Tx, teams: Collection[UUID] | None) -> dict[str, object]:
    return {
        "org": org_of(tx), "me": tx.user_id, "any": teams is None, "teams": list(teams or ()),
    }  # fmt: skip


async def deleted(tx: Tx, teams: Collection[UUID] | None) -> list[DeletedProject]:
    """The newest first. See `restore` for `teams`."""
    rows = await tx.all(
        f"SELECT id, code, name, deleted_at FROM work.project p WHERE {_RESTORABLE}"  # noqa: S608
        " ORDER BY deleted_at DESC, id LIMIT 500",
        **_asker(tx, teams),
    )
    return [read(DeletedProject, r) for r in rows]
