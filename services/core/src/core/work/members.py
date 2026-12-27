"""Who is on a project and in which role: people, or teams as one."""

from collections.abc import Collection
from datetime import datetime
from typing import Literal, get_args
from uuid import UUID

from pydantic import BaseModel

from core.identity.public import OrgContext, team_people, teams_of
from core.kit import audit, events
from core.kit.authz import Authz
from core.kit.db import Module, Tx
from core.kit.errors import Problem, not_found
from core.kit.events import EventData
from core.kit.runtime import Runtime
from core.work import grants
from core.work.base import hold, org_of, read
from core.work.happenings import MEMBERS_CHANGED

Kind = Literal["user", "team"]
# Clients come by invitation, as guests: see `guests_api`
StaffRole = Literal["lead", "manager", "contributor", "viewer"]
STAFF: tuple[StaffRole, ...] = get_args(StaffRole)


class Row(BaseModel):
    principal_kind: Kind
    principal_id: UUID
    role: str
    version: int
    took_access_at: datetime | None


class PrivateProject(BaseModel):
    """What an administrator may know of a project that is closed to them."""

    id: UUID
    code: str
    name: str
    lead_ids: list[UUID]


async def rows(tx: Tx, project_id: UUID) -> list[Row]:
    found = await tx.all(
        "SELECT principal_kind, principal_id, role, version, took_access_at"
        " FROM work.project_member WHERE org_id = :org AND project_id = :p"
        " ORDER BY array_position(ARRAY['lead', 'manager', 'contributor', 'viewer', 'client'],"
        "                         role), created_at, principal_id",
        org=org_of(tx), p=project_id,
    )  # fmt: skip
    return [read(Row, r) for r in found]


async def staff_of(run: Runtime, org_id: UUID, project_id: UUID) -> dict[UUID, StaffRole]:
    """Everyone who works on the project, through a team or not, with their strongest role. Only
    they can own a task or help with one: a client never does internal work."""
    async with run.db.transaction(Module.WORK, org_id=org_id) as tx:
        on = await rows(tx, project_id)
    teams = {m.principal_id for m in on if m.principal_kind == "team"}
    inside = await team_people(run, org_id, teams)
    found: dict[UUID, StaffRole] = {}
    for role in STAFF:  # strongest first
        for m in on:
            if m.role == role:
                people = {m.principal_id} if m.principal_kind == "user" else inside[m.principal_id]
                for person in people:
                    found.setdefault(person, role)
    return found


async def require_lead(run: Runtime, org: OrgContext, project_id: UUID) -> list[UUID]:
    """Only a lead may go on. Returns the lead's teams, for `lead`, which checks once more inside
    the change."""
    await run.authz.require_change(
        org.user_id, "can_manage", f"project:{project_id}", visible="can_view_internal"
    )
    return await teams_of(run, org.org_id, org.user_id)


async def leads(tx: Tx, project_id: UUID, person: UUID | None, teams: Collection[UUID]) -> bool:
    return bool(
        await tx.value(
            "SELECT true FROM work.project_member WHERE org_id = :org AND project_id = :p"
            " AND role = 'lead' AND ((principal_kind = 'user' AND principal_id = :who)"
            "   OR (principal_kind = 'team' AND principal_id = ANY(:teams))) LIMIT 1",
            org=org_of(tx), p=project_id, who=person, teams=list(teams),
        )
    )  # fmt: skip


async def lead(
    tx: Tx, project_id: UUID, teams: Collection[UUID], *, archived_too: bool = False
) -> None:
    """Call first in every change that only a lead may make. Their role was checked before this
    transaction began, and someone may have taken it away since. Also makes such changes wait
    for each other, so two leads cannot both be the last to leave."""
    await hold(tx, project_id, "UPDATE", archived_too=archived_too)
    if not await leads(tx, project_id, tx.user_id, teams):
        raise Problem(403, "not_allowed", "Your role does not allow this")


async def _one(tx: Tx, project_id: UUID, principal_id: UUID) -> Row:
    row = await tx.one(
        "SELECT principal_kind, principal_id, role, version, took_access_at"
        " FROM work.project_member WHERE org_id = :org AND project_id = :p AND principal_id = :id",
        org=org_of(tx), p=project_id, id=principal_id,
    )  # fmt: skip
    if row is None:
        raise not_found()
    return read(Row, row)


async def add(
    tx: Tx, authz: Authz, project_id: UUID, principal_id: UUID, role: str,
    *, kind: Kind = "user", took_access: bool = False,
) -> None:  # fmt: skip
    if not await tx.run(
        "INSERT INTO work.project_member"
        " (org_id, project_id, principal_kind, principal_id, role, took_access_at)"
        " VALUES (:org, :project, :kind, :id, :role, CASE WHEN :took THEN now() END)"
        " ON CONFLICT DO NOTHING",
        org=org_of(tx), project=project_id, kind=kind, id=principal_id, role=role,
        took=took_access,
    ):  # fmt: skip
        raise Problem(409, "already_there", "Already on the project")
    await changed(
        tx, project_id, {"person" if kind == "user" else "team": str(principal_id), "role": role},
        action="project.access_taken" if took_access else "project.members_changed",
    )  # fmt: skip
    await grants.sync_after_commit(tx, authz, project_id)


async def change(
    tx: Tx, authz: Authz, project_id: UUID, principal_id: UUID, version: int, role: StaffRole
) -> Row | None:
    """None when someone else changed it first."""
    now = await _one(tx, project_id, principal_id)
    if now.version != version:
        return None
    if now.role == role:
        return now
    if now.role == "client":
        raise Problem(422, "guest", "Guests can only be on a project as its client")
    if now.role == "lead":
        await _not_the_last_lead(tx, project_id, principal_id)
    await tx.run(
        "UPDATE work.project_member SET role = :role, version = version + 1"
        " WHERE org_id = :org AND project_id = :p AND principal_id = :id",
        org=org_of(tx), p=project_id, id=principal_id, role=role,
    )  # fmt: skip
    await _changed_from(tx, project_id, now, role)
    await grants.sync_after_commit(tx, authz, project_id)
    return await _one(tx, project_id, principal_id)


async def remove(tx: Tx, authz: Authz, project_id: UUID, principal_id: UUID) -> None:
    await hold(tx, project_id, "UPDATE", archived_too=True)
    now = await _one(tx, project_id, principal_id)
    if now.role == "lead":
        await _not_the_last_lead(tx, project_id, principal_id)
    await tx.run(
        "DELETE FROM work.project_member"
        " WHERE org_id = :org AND project_id = :p AND principal_id = :id",
        org=org_of(tx), p=project_id, id=principal_id,
    )  # fmt: skip
    await _changed_from(tx, project_id, now, "none")
    await grants.sync_after_commit(tx, authz, project_id)


async def _not_the_last_lead(tx: Tx, project_id: UUID, principal_id: UUID) -> None:
    """A team does not count, because it can be emptied elsewhere."""
    if not await tx.value(
        "SELECT true FROM work.project_member WHERE org_id = :org AND project_id = :p"
        " AND role = 'lead' AND principal_kind = 'user' AND principal_id <> :id LIMIT 1",
        org=org_of(tx), p=project_id, id=principal_id,
    ):  # fmt: skip
        raise Problem(409, "last_lead", "A project needs a lead. Make someone else one first")


async def _changed_from(tx: Tx, project_id: UUID, now: Row, role: str) -> None:
    who = "person" if now.principal_kind == "user" else "team"
    await changed(
        tx, project_id, {who: str(now.principal_id), "role_before": now.role, "role": role}
    )


async def changed(
    tx: Tx, project_id: UUID, facts: dict[str, str],
    *, action: audit.Action = "project.members_changed",
) -> None:  # fmt: skip
    # The named lead is always someone who holds the role. When they lose it, the longest-serving
    # lead takes their place, or nobody does.
    version: int = await tx.value(
        "UPDATE work.project p SET version = version + 1, lead_id = ("
        "   SELECT m.principal_id FROM work.project_member m WHERE m.org_id = p.org_id"
        "   AND m.project_id = p.id AND m.role = 'lead' AND m.principal_kind = 'user'"
        "   ORDER BY m.principal_id = p.lead_id DESC NULLS LAST, m.created_at, m.principal_id"
        "   LIMIT 1) WHERE org_id = :org AND id = :id RETURNING version",
        org=org_of(tx), id=project_id,
    )  # fmt: skip
    await events.emit(
        tx, MEMBERS_CHANGED, subject=project_id, key=project_id, data=EventData(version=version)
    )
    await audit.record(tx, action, target=project_id, kind="project", **facts)


async def closed_to(tx: Tx, teams: Collection[UUID]) -> list[PrivateProject]:
    """For an administrator, by name and lead only: private projects they are not on, and any that
    has nobody to lead it."""
    found = await tx.all(
        "SELECT p.id, p.code, p.name, ARRAY("
        "   SELECT m.principal_id FROM work.project_member m WHERE m.org_id = p.org_id"
        "   AND m.project_id = p.id AND m.role = 'lead' AND m.principal_kind = 'user') AS lead_ids"
        " FROM work.project p WHERE p.org_id = :org AND p.deleted_at IS NULL"
        " AND (NOT EXISTS (SELECT FROM work.project_member m WHERE m.org_id = p.org_id"
        "     AND m.project_id = p.id AND m.role = 'lead')"
        "   OR p.visibility = 'private' AND NOT EXISTS ("
        "   SELECT FROM work.project_member m WHERE m.org_id = p.org_id AND m.project_id = p.id"
        "   AND ((m.principal_kind = 'user' AND m.principal_id = :me)"
        "     OR (m.principal_kind = 'team' AND m.principal_id = ANY(:teams)))))"
        " ORDER BY p.name, p.id LIMIT 500",
        org=org_of(tx), me=tx.user_id, teams=list(teams),
    )  # fmt: skip
    return [read(PrivateProject, r) for r in found]


async def take_access(tx: Tx, authz: Authz, project_id: UUID) -> None:
    """An administrator lets themself in as a lead. The other leads see that it happened."""
    assert tx.user_id is not None  # noqa: S101
    await hold(tx, project_id, "UPDATE", archived_too=True)
    # In place of a lesser role they may have there
    await tx.run(
        "DELETE FROM work.project_member WHERE org_id = :org AND project_id = :p"
        " AND principal_kind = 'user' AND principal_id = :me AND role <> 'lead'",
        org=org_of(tx), p=project_id, me=tx.user_id,
    )  # fmt: skip
    await add(tx, authz, project_id, tx.user_id, "lead", took_access=True)
