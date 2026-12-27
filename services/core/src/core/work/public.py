"""What other parts may use from the work module."""

from collections.abc import Collection
from uuid import UUID

from pydantic import BaseModel

from core.identity.public import team_people
from core.kit.db import Module
from core.kit.events import Envelope
from core.kit.runtime import Runtime
from core.work import grants, projects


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
            "SELECT id, code, name, client_id, archived_at IS NOT NULL AS archived"
            " FROM work.project WHERE org_id = :org AND id = ANY(:ids) AND deleted_at IS NULL",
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
