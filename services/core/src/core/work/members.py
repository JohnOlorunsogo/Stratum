"""Who is on a project and in which role: people, or teams as one."""

from collections.abc import Collection
from datetime import datetime
from typing import Literal, get_args
from uuid import UUID

from pydantic import BaseModel

from core.identity.public import MEMBER_ENDED, TEAM_ENDED, OrgContext, team_people, teams_of
from core.kit import audit, events
from core.kit.authz import Authz
from core.kit.db import Module, Tx
from core.kit.errors import Problem, not_found
from core.kit.events import Envelope, EventData, Reader
from core.kit.runtime import Runtime
from core.work import grants
from core.work.base import org_of, read
from core.work.happenings import MEMBERS_CHANGED

Kind = Literal["user", "team"]
# Clients come with the client portal, by invitation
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


async def lead(tx: Tx, project_id: UUID, teams: Collection[UUID]) -> None:
    """Call first in every change that only a lead may make. Their role was checked before this
    transaction began, and someone may have taken it away since. Also makes such changes wait
    for each other, so two leads cannot both be the last to leave."""
    await _hold(tx, project_id)
    if not await tx.value(
        "SELECT true FROM work.project_member WHERE org_id = :org AND project_id = :p"
        " AND role = 'lead' AND ((principal_kind = 'user' AND principal_id = :me)"
        "   OR (principal_kind = 'team' AND principal_id = ANY(:teams))) LIMIT 1",
        org=org_of(tx), p=project_id, me=tx.user_id, teams=list(teams),
    ):  # fmt: skip
        raise Problem(403, "not_allowed", "Your role does not allow this")


async def _hold(tx: Tx, project_id: UUID) -> None:
    if not await tx.value(
        "SELECT true FROM work.project WHERE org_id = :org AND id = :p AND deleted_at IS NULL"
        " FOR UPDATE",
        org=org_of(tx), p=project_id,
    ):  # fmt: skip
        raise not_found()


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
    await _hold(tx, project_id)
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
    """Private projects this administrator is not on, by name and lead only."""
    found = await tx.all(
        "SELECT p.id, p.code, p.name, ARRAY("
        "   SELECT m.principal_id FROM work.project_member m WHERE m.org_id = p.org_id"
        "   AND m.project_id = p.id AND m.role = 'lead' AND m.principal_kind = 'user') AS lead_ids"
        " FROM work.project p WHERE p.org_id = :org AND p.visibility = 'private'"
        " AND p.deleted_at IS NULL AND NOT EXISTS ("
        "   SELECT FROM work.project_member m WHERE m.org_id = p.org_id AND m.project_id = p.id"
        "   AND ((m.principal_kind = 'user' AND m.principal_id = :me)"
        "     OR (m.principal_kind = 'team' AND m.principal_id = ANY(:teams))))"
        " ORDER BY p.name, p.id LIMIT 500",
        org=org_of(tx), me=tx.user_id, teams=list(teams),
    )  # fmt: skip
    return [read(PrivateProject, r) for r in found]


async def take_access(tx: Tx, authz: Authz, project_id: UUID) -> None:
    """An administrator lets themself in as a lead. The other leads see that it happened."""
    assert tx.user_id is not None  # noqa: S101
    await _hold(tx, project_id)
    await add(tx, authz, project_id, tx.user_id, "lead", took_access=True)


class Leavers(Reader):
    """Leaving the organization ends every project role too. Otherwise someone invited back later
    would quietly have them all again. The same goes for a team that is removed."""

    name = "work.leavers"
    topics = ("identity.events",)
    module = Module.WORK

    async def handle(self, tx: Tx, event: Envelope) -> None:
        kinds: dict[str, Kind] = {MEMBER_ENDED.name: "user", TEAM_ENDED.name: "team"}
        kind = kinds.get(event.type)
        if kind is None:
            return
        # Not what they were given after coming back, if this runs late
        for row in await tx.all(
            "DELETE FROM work.project_member WHERE org_id = :org AND principal_kind = :kind"
            " AND principal_id = :id AND created_at <= CAST(:at AS timestamptz)"
            " RETURNING project_id, role",
            org=org_of(tx), kind=kind, id=UUID(event.subject), at=event.time,
        ):  # fmt: skip
            who = "person" if kind == "user" else "team"
            await changed(
                tx, row.project_id, {who: event.subject, "role_before": row.role, "role": "none"}
            )
