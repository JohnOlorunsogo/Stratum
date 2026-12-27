"""What other parts may use from the work module."""

from collections.abc import Collection
from uuid import UUID

from pydantic import BaseModel

from core.identity.public import team_people
from core.kit.db import Module
from core.kit.events import Envelope
from core.kit.runtime import Runtime
from core.work import grants, projects
from core.work.happenings import PROJECT_CHANGED

__all__ = [
    "PROJECT_CHANGED", "ProjectFacts", "TaskFacts", "approvers", "client_names",
    "last_event_number", "project_ends_access", "project_facts", "project_people", "task_facts",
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
            "SELECT id, project_id, number, title FROM work.task"
            " WHERE org_id = :org AND id = ANY(:ids) AND deleted_at IS NULL",
            org=org_id, ids=list(ids),
        )  # fmt: skip
    return {r.id: TaskFacts.model_validate(r, from_attributes=True) for r in rows}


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
    async with run.db.transaction(Module.WORK, org_id=org_id) as tx:
        rows = await tx.all(
            "SELECT DISTINCT m.principal_kind, m.principal_id FROM work.project_member m"
            " JOIN work.project p ON p.org_id = m.org_id AND p.id = m.project_id"
            " WHERE m.org_id = :org AND m.role IN ('lead', 'manager') AND p.deleted_at IS NULL",
            org=org_id,
        )  # fmt: skip
    teams = {r.principal_id for r in rows if r.principal_kind == "team"}
    found = {r.principal_id for r in rows if r.principal_kind == "user"}
    for people in (await team_people(run, org_id, teams)).values():
        found |= people
    return found
