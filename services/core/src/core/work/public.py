"""What other parts may use from the work module."""

from collections.abc import Collection
from datetime import date
from uuid import UUID

from pydantic import BaseModel

from core.identity.public import OrgContext, team_people, teams_of
from core.kit.db import Module
from core.kit.events import Envelope
from core.kit.runtime import Runtime
from core.work import grants, projects
from core.work.happenings import PROJECT_CHANGED, PROJECT_PURGED, TASK_PURGED

__all__ = [
    "PROJECT_CHANGED", "PROJECT_PURGED", "TASK_PURGED", "DueTask", "ProjectFacts", "TaskFacts",
    "approvers", "client_names",
    "due_tasks", "last_event_number", "leaders", "project_ends_access", "project_facts",
    "project_people", "projects_of", "task_facts", "task_people",
]  # fmt: skip


async def last_event_number(run: Runtime, org_id: UUID, project_id: UUID) -> int | None:
    """None when the organization has no such project."""
    async with run.db.transaction(Module.WORK, org_id=org_id) as tx:
        if await projects.get(tx, project_id) is None:
            return None
        return await projects.last_event_number(tx, project_id)


def project_ends_access(event: Envelope) -> str | None:
    """The project that may just have closed to someone."""
    return event.subject if grants.changes_access(event) else None


class ProjectFacts(BaseModel):
    id: UUID
    code: str
    name: str
    client_id: UUID | None
    client_name: str | None
    client_currency: str | None
    archived: bool


class TaskFacts(BaseModel):
    id: UUID
    project_id: UUID
    number: int
    title: str
    status: str
    due_on: date | None


async def project_facts(
    run: Runtime, org_id: UUID, ids: Collection[UUID]
) -> dict[UUID, ProjectFacts]:
    """Those of these projects that are not deleted. Show them only to who may see them."""
    if not ids:
        return {}
    async with run.db.transaction(Module.WORK, org_id=org_id) as tx:
        rows = await tx.all(
            "SELECT p.id, p.code, p.name, p.client_id, c.name AS client_name,"
            "   c.currency AS client_currency, p.archived_at IS NOT NULL AS archived"
            " FROM work.project p LEFT JOIN work.client c"
            "   ON c.org_id = p.org_id AND c.id = p.client_id"
            " WHERE p.org_id = :org AND p.id = ANY(:ids) AND p.deleted_at IS NULL",
            org=org_id, ids=list(ids),
        )  # fmt: skip
    return {r.id: ProjectFacts.model_validate(r, from_attributes=True) for r in rows}


async def task_facts(run: Runtime, org_id: UUID, ids: Collection[UUID]) -> dict[UUID, TaskFacts]:
    """Those of these tasks that are not deleted. Show them only to who may see their project."""
    if not ids:
        return {}
    async with run.db.transaction(Module.WORK, org_id=org_id) as tx:
        rows = await tx.all(
            "SELECT t.id, t.project_id, t.number, t.title, s.name AS status, t.due_on"
            " FROM work.task t JOIN work.workflow_status s"
            "   ON s.org_id = t.org_id AND s.id = t.status_id"
            " WHERE t.org_id = :org AND t.id = ANY(:ids) AND t.deleted_at IS NULL",
            org=org_id, ids=list(ids),
        )  # fmt: skip
    return {r.id: TaskFacts.model_validate(r, from_attributes=True) for r in rows}


async def projects_of(run: Runtime, org: OrgContext, *, mine: bool = False) -> set[UUID]:
    """The projects whose inside this person may see. With `mine`, only those they are on, and not
    archived."""
    teams = await teams_of(run, org.org_id, org.user_id)
    async with run.db.transaction(Module.WORK, org_id=org.org_id, user_id=org.user_id) as tx:
        rows = await tx.all(
            "SELECT p.id FROM work.project p WHERE p.org_id = :org AND p.deleted_at IS NULL"  # noqa: S608
            f" AND {projects.MAY_SEE} AND NOT (:mine AND p.archived_at IS NOT NULL)",
            org=org.org_id, person=org.user_id, teams=teams, mine=mine,
            open=org.role != "guest" and not mine,
        )  # fmt: skip
    seen = await run.authz.which(
        org.user_id, "can_view_internal", [f"project:{r.id}" for r in rows]
    )
    return {UUID(o.removeprefix("project:")) for o in seen}


async def project_people(run: Runtime, org_id: UUID, project_id: UUID) -> set[UUID]:
    """Everyone on it, through a team or not."""
    async with run.db.transaction(Module.WORK, org_id=org_id) as tx:
        rows = await tx.all(
            "SELECT principal_kind, principal_id FROM work.project_member"
            " WHERE org_id = :org AND project_id = :p",
            org=org_id, p=project_id,
        )  # fmt: skip
    teams = {r.principal_id for r in rows if r.principal_kind == "team"}
    in_teams = (await team_people(run, org_id, teams)).values()
    return {r.principal_id for r in rows if r.principal_kind == "user"}.union(*in_teams)


async def leaders(run: Runtime, org_id: UUID, project_id: UUID) -> set[UUID]:
    """Who leads or manages it, through a team or not."""
    return await _of_roles(run, org_id, ("lead", "manager"), project_id)


async def task_people(run: Runtime, org_id: UUID, task_id: UUID) -> set[UUID]:
    """Its owner and contributors, unless it is deleted."""
    async with run.db.transaction(Module.WORK, org_id=org_id) as tx:
        rows = await tx.all(
            "SELECT owner_id AS id FROM work.task"
            " WHERE org_id = :org AND id = :task AND deleted_at IS NULL AND owner_id IS NOT NULL"
            " UNION SELECT c.user_id FROM work.task_contributor c"
            " JOIN work.task t ON t.org_id = c.org_id AND t.id = c.task_id"
            " WHERE c.org_id = :org AND c.task_id = :task AND t.deleted_at IS NULL",
            org=org_id, task=task_id,
        )  # fmt: skip
    return {r.id for r in rows}


class DueTask(BaseModel):
    id: UUID
    project_id: UUID
    due_on: date


async def due_tasks(
    run: Runtime, org_id: UUID, user_id: UUID, first: date, last: date
) -> list[DueTask]:
    """What this person still has to do by a day in this range, in projects that are going on."""
    async with run.db.transaction(Module.WORK, org_id=org_id) as tx:
        rows = await tx.all(
            "SELECT t.id, t.project_id, t.due_on FROM work.task t"
            " JOIN work.workflow_status s ON s.org_id = t.org_id AND s.id = t.status_id"
            " JOIN work.project p ON p.org_id = t.org_id AND p.id = t.project_id"
            " WHERE t.org_id = :org AND t.due_on BETWEEN :first AND :last"
            "   AND t.deleted_at IS NULL AND s.category NOT IN ('done', 'cancelled')"
            "   AND p.deleted_at IS NULL AND p.archived_at IS NULL"
            "   AND (t.owner_id = :who OR EXISTS (SELECT FROM work.task_contributor c"
            "     WHERE c.org_id = t.org_id AND c.task_id = t.id AND c.user_id = :who))"
            " ORDER BY t.due_on, t.id LIMIT 500",
            org=org_id, who=user_id, first=first, last=last,
        )  # fmt: skip
    return [DueTask.model_validate(r, from_attributes=True) for r in rows]


async def client_names(run: Runtime, org_id: UUID, ids: Collection[UUID]) -> dict[UUID, str]:
    """Those of these clients that exist. Every member may see them, guests may not."""
    if not ids:
        return {}
    async with run.db.transaction(Module.WORK, org_id=org_id) as tx:
        rows = await tx.all(
            "SELECT id, name FROM work.client WHERE org_id = :org AND id = ANY(:ids)",
            org=org_id, ids=list(ids),
        )  # fmt: skip
    return {r.id: r.name for r in rows}


async def approvers(run: Runtime, org_id: UUID) -> set[UUID]:
    """Everyone who leads or manages any project here, through a team or not."""
    return await _of_roles(run, org_id, ("lead", "manager"), None)


async def _of_roles(
    run: Runtime, org_id: UUID, roles: Collection[str], project_id: UUID | None
) -> set[UUID]:
    async with run.db.transaction(Module.WORK, org_id=org_id) as tx:
        rows = await tx.all(
            "SELECT DISTINCT m.principal_kind, m.principal_id FROM work.project_member m"
            " JOIN work.project p ON p.org_id = m.org_id AND p.id = m.project_id"
            " WHERE m.org_id = :org AND m.role = ANY(:roles) AND p.deleted_at IS NULL"
            "   AND (CAST(:p AS uuid) IS NULL OR p.id = :p)",
            org=org_id, roles=list(roles), p=project_id,
        )  # fmt: skip
    teams = {r.principal_id for r in rows if r.principal_kind == "team"}
    found = {r.principal_id for r in rows if r.principal_kind == "user"}
    for people in (await team_people(run, org_id, teams)).values():
        found |= people
    return found
