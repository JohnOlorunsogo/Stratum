"""How a project stands, on one page: progress, what is late, its milestones, and what waits for the
client."""

from datetime import date
from typing import Any
from uuid import UUID

from pydantic import BaseModel

from core.kit.db import Tx
from core.work.base import org_of, read
from core.work.tasks import Approval

# Of each list. The rest is only counted
MOST = 10


class Part(BaseModel):
    """A task, as far as this page needs it."""

    id: UUID
    number: int
    title: str
    due_on: date | None
    owner_id: UUID | None
    done: bool
    late: bool
    approval: Approval | None


class ProjectSummary(BaseModel):
    # Cancelled tasks are left out, and of a task with subtasks only those count
    tasks: int
    tasks_done: int
    late: int
    # The longest overdue first
    late_items: list[Part]
    milestones: int
    milestones_done: int
    # The next ones first, then those that were reached last
    milestone_items: list[Part]
    # Tasks on which it is the client's turn. Approvals of files are with the approvals
    waiting: int
    waiting_items: list[Part]


_FROM = (
    " FROM work.task t JOIN work.workflow_status s ON s.org_id = t.org_id AND s.id = t.status_id"
    " WHERE t.org_id = :org AND t.project_id = :p AND t.deleted_at IS NULL"
    " AND s.category <> 'cancelled'"
)
_LATE = "(t.due_on < CAST(:today AS date) AND s.category <> 'done')"
_WAITS = "(s.category <> 'done' AND (t.waits_for_client OR t.approval = 'asked'))"
_LEAF = (
    "NOT EXISTS (SELECT FROM work.task c WHERE c.org_id = t.org_id AND c.parent_id = t.id"
    " AND c.deleted_at IS NULL)"
)


async def of_project(tx: Tx, project_id: UUID, today: date) -> ProjectSummary:
    """`today` is where the reader is."""
    given: dict[str, Any] = {"org": org_of(tx), "p": project_id, "today": today}

    async def items(where: str, order: str) -> list[Part]:
        rows = await tx.all(
            "SELECT t.id, t.number, t.title, t.due_on, t.owner_id, t.approval,"
            f"   s.category = 'done' AS done, coalesce({_LATE}, false) AS late"
            f"{_FROM} AND {where} ORDER BY {order}, t.id LIMIT {MOST}",
            **given,
        )
        return [read(Part, r) for r in rows]

    counts = await tx.one(
        f"SELECT count(*) FILTER (WHERE {_LEAF}) AS tasks,"
        f"   count(*) FILTER (WHERE {_LEAF} AND s.category = 'done') AS tasks_done,"
        f"   count(*) FILTER (WHERE {_LATE}) AS late,"
        "    count(*) FILTER (WHERE t.milestone) AS milestones,"
        "    count(*) FILTER (WHERE t.milestone AND s.category = 'done') AS milestones_done,"
        f"   count(*) FILTER (WHERE {_WAITS}) AS waiting{_FROM}",
        **given,
    )
    assert counts is not None  # noqa: S101
    return ProjectSummary(
        **counts._mapping,
        late_items=await items(_LATE, "t.due_on"),
        milestone_items=await items(
            "t.milestone",
            "s.category = 'done', CASE WHEN s.category <> 'done' THEN t.due_on END NULLS LAST,"
            " t.due_on DESC NULLS LAST",
        ),
        waiting_items=await items(_WAITS, "t.due_on NULLS LAST"),
    )
