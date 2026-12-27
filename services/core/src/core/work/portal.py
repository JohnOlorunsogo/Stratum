"""What clients see of a project: an approved list of fields, and nothing else. Whatever is added to
a project or a task stays out of here until someone puts it in."""

from collections.abc import Collection
from datetime import date
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel

from core.kit.db import Tx
from core.work.base import org_of, read
from core.work.projects import ProjectStatus
from core.work.tasks import Approval

# Not the name of the status, which is the team's own word for it
Stage = Literal["planned", "going_on", "done"]


class ClientProject(BaseModel):
    id: UUID
    name: str
    client: str | None
    # Whom to turn to
    lead_id: UUID | None
    status: ProjectStatus
    start_on: date | None
    due_on: date | None
    archived: bool
    # Of what is shared. What is not shared must not show through a number either
    shared: int
    shared_done: int
    # Shared tasks on which it is their turn
    waiting: int


class ClientItem(BaseModel):
    """A shared task or milestone."""

    id: UUID
    title: str
    milestone: bool
    start_on: date | None
    due_on: date | None
    stage: Stage
    note: str | None
    waits_for_client: bool
    needs_approval: bool
    approval: Approval | None


_SHARED = (
    " FROM work.task t JOIN work.workflow_status s ON s.org_id = t.org_id AND s.id = t.status_id"
    " WHERE t.org_id = :org AND t.client_visible AND t.deleted_at IS NULL"
    " AND s.category <> 'cancelled'"
)


async def projects(tx: Tx, ids: Collection[UUID]) -> list[ClientProject]:
    """Ask only about those the person may see. The newest first."""
    rows = await tx.all(
        "SELECT p.id, p.name, c.name AS client, p.lead_id, p.status, p.start_on, p.due_on,"  # noqa: S608
        "   p.archived_at IS NOT NULL AS archived, n.shared, n.shared_done, n.waiting"
        " FROM work.project p LEFT JOIN work.client c ON c.org_id = p.org_id AND c.id = p.client_id"
        " CROSS JOIN LATERAL (SELECT count(*) AS shared,"
        "     count(*) FILTER (WHERE s.category = 'done') AS shared_done,"
        "     count(*) FILTER (WHERE t.waits_for_client AND s.category <> 'done') AS waiting"
        f"  {_SHARED} AND t.project_id = p.id) n"
        " WHERE p.org_id = :org AND p.id = ANY(:ids) AND p.deleted_at IS NULL"
        " ORDER BY p.archived_at IS NOT NULL, p.id DESC",
        org=org_of(tx), ids=list(ids),
    )  # fmt: skip
    return [read(ClientProject, r) for r in rows]


async def of_client(tx: Tx, person: UUID) -> list[UUID]:
    """The projects someone is the client of."""
    rows: Any = await tx.all(
        "SELECT project_id FROM work.project_member WHERE org_id = :org AND principal_kind = 'user'"
        " AND principal_id = :who AND role = 'client'",
        org=org_of(tx), who=person,
    )  # fmt: skip
    return [r.project_id for r in rows]


async def items(tx: Tx, project_id: UUID) -> list[ClientItem]:
    """Everything shared, in the order of the plan."""
    rows = await tx.all(
        "SELECT t.id, t.title, t.milestone, t.start_on, t.due_on, t.client_note AS note,"
        "   t.waits_for_client AND s.category <> 'done' AS waits_for_client, t.needs_approval,"
        "   t.approval, CASE s.category WHEN 'done' THEN 'done' WHEN 'active' THEN 'going_on'"
        "     ELSE 'planned' END AS stage"
        f"{_SHARED} AND t.project_id = :p ORDER BY t.due_on NULLS LAST, t.rank, t.id",
        org=org_of(tx), p=project_id,
    )  # fmt: skip
    return [read(ClientItem, r) for r in rows]


async def is_shared(tx: Tx, project_id: UUID, task_id: UUID) -> bool:
    return bool(
        await tx.value(
            f"SELECT true{_SHARED} AND t.project_id = :p AND t.id = :t",
            org=org_of(tx), p=project_id, t=task_id,
        )
    )  # fmt: skip
