"""How all projects stand together, for the dashboards of owners and administrators.

Everything here takes the projects to count: only those the reader may see.
"""

from collections.abc import Collection, Mapping
from datetime import date, datetime, timedelta
from uuid import UUID

from pydantic import BaseModel

from core.kit.db import Tx
from core.work.base import org_of, read
from core.work.projects import Health, ProjectStatus


class Standing(BaseModel):
    """One project that is going on."""

    id: UUID
    name: str
    client_id: UUID | None
    client: str | None
    status: ProjectStatus
    health: Health | None
    start_on: date | None
    due_on: date | None
    has_lead: bool
    tasks: int
    tasks_done: int
    late: int


class WeekOfWork(BaseModel):
    # Its Monday
    week_on: date
    finished: int
    added: int


class Milestone(BaseModel):
    id: UUID
    number: int
    title: str
    project_id: UUID
    project: str
    due_on: date
    # It cannot be done before the client approves it
    needs_approval: bool


class Turn(BaseModel):
    """A task where the client has to do something."""

    task_id: UUID
    project_id: UUID
    since: datetime


_GOING_ON = "p.deleted_at IS NULL AND p.archived_at IS NULL AND p.status <> 'completed'"
_OPEN = "s.category NOT IN ('done', 'cancelled')"
_TASKS = (
    " FROM work.task t JOIN work.workflow_status s ON s.org_id = t.org_id AND s.id = t.status_id"
    " WHERE t.org_id = :org AND t.project_id = ANY(:ids) AND t.deleted_at IS NULL"
)
_STATUSES = "SELECT id FROM work.workflow_status WHERE org_id = :org"


async def counts(
    tx: Tx, ids: Collection[UUID], today: date, first: date, last: date
) -> tuple[dict[UUID, tuple[int, int, int]], list[WeekOfWork]]:
    """Of each project its tasks, those done and those late. And the tasks finished and added in
    each week between two Mondays, weeks without any too.

    Of a task with subtasks only those count, except when it is late: as on the page of a project.
    All from one look at every task, with the statuses and the subtasks found once for all of them.
    Joined, or asked for each task alone, they take seconds once the database settles on one plan
    for every caller."""
    rows = await tx.all(
        "WITH parent AS MATERIALIZED (SELECT DISTINCT c.parent_id FROM work.task c"  # noqa: S608
        "    WHERE c.org_id = :org AND c.parent_id IS NOT NULL AND c.deleted_at IS NULL),"
        " t AS MATERIALIZED (SELECT t.project_id, t.due_on, t.created_at, t.completed_at,"
        f"   t.status_id IN ({_STATUSES} AND category = 'done') AS done,"
        f"   t.status_id IN ({_STATUSES} AND category = 'cancelled') AS cancelled,"
        "    t.id NOT IN (SELECT parent_id FROM parent) AS leaf FROM work.task t"
        "    WHERE t.org_id = :org AND t.project_id = ANY(:ids) AND t.deleted_at IS NULL),"
        " w AS (SELECT completed_at AS at, 1 AS f, 0 AS a FROM t"
        "    WHERE leaf AND done AND completed_at >= :first"
        "    UNION ALL SELECT created_at, 0, 1 FROM t WHERE leaf AND created_at >= :first)"
        " SELECT project_id, CAST(NULL AS date) AS week_on, count(*) FILTER (WHERE leaf) AS x,"
        "    count(*) FILTER (WHERE leaf AND done) AS y,"
        "    count(*) FILTER (WHERE due_on < CAST(:today AS date) AND NOT done) AS z"
        "  FROM t WHERE NOT cancelled GROUP BY project_id"
        " UNION ALL SELECT NULL, CAST(date_trunc('week', at AT TIME ZONE 'UTC') AS date),"
        "    sum(f), sum(a), 0 FROM w GROUP BY 2",
        org=org_of(tx), ids=list(ids), today=today, first=first,
    )  # fmt: skip
    by_week = {r.week_on: r for r in rows if r.week_on}
    weeks = []
    for n in range((last - first).days // 7 + 1):
        r = by_week.get(day := first + timedelta(days=7 * n))
        weeks.append(WeekOfWork(week_on=day, finished=r.x if r else 0, added=r.y if r else 0))
    return {r.project_id: (r.x, r.y, r.z) for r in rows if r.project_id}, weeks


async def standings(
    tx: Tx, ids: Collection[UUID], counted: Mapping[UUID, tuple[int, int, int]]
) -> list[Standing]:
    rows = await tx.all(
        "SELECT p.id, p.name, p.client_id, c.name AS client, p.status, p.health,"  # noqa: S608
        "   p.start_on, p.due_on, EXISTS (SELECT FROM work.project_member m"
        "     WHERE m.org_id = p.org_id AND m.project_id = p.id AND m.role = 'lead') AS has_lead"
        " FROM work.project p LEFT JOIN work.client c ON c.org_id = p.org_id AND c.id = p.client_id"
        f" WHERE p.org_id = :org AND p.id = ANY(:ids) AND {_GOING_ON} ORDER BY lower(p.name), p.id",
        org=org_of(tx), ids=list(ids),
    )  # fmt: skip
    found = []
    for r in rows:
        tasks, done, late = counted.get(r.id, (0, 0, 0))
        found.append(Standing(**r._mapping, tasks=tasks, tasks_done=done, late=late))
    return found


async def going_on(tx: Tx) -> set[UUID]:
    """Of the whole organization. Only to count those that are left out."""
    rows = await tx.all(
        f"SELECT p.id FROM work.project p WHERE p.org_id = :org AND {_GOING_ON}",  # noqa: S608
        org=org_of(tx),
    )
    return {r.id for r in rows}


async def milestones(tx: Tx, ids: Collection[UUID], first: date, last: date) -> list[Milestone]:
    """Those still to be reached, the next ones first."""
    rows = await tx.all(
        "SELECT t.id, t.number, t.title, t.project_id, p.name AS project, t.due_on,"  # noqa: S608
        "   t.needs_approval FROM work.task t"
        " JOIN work.workflow_status s ON s.org_id = t.org_id AND s.id = t.status_id"
        " JOIN work.project p ON p.org_id = t.org_id AND p.id = t.project_id"
        " WHERE t.org_id = :org AND t.project_id = ANY(:ids) AND t.deleted_at IS NULL"
        f"  AND t.milestone AND {_OPEN} AND t.due_on BETWEEN :first AND :last AND {_GOING_ON}"
        " ORDER BY t.due_on, lower(p.name), t.id LIMIT 200",
        org=org_of(tx), ids=list(ids), first=first, last=last,
    )  # fmt: skip
    return [read(Milestone, r) for r in rows]


async def turns(tx: Tx, ids: Collection[UUID]) -> list[Turn]:
    """Since when it is the client's turn. What they are asked to approve, collaboration knows."""
    rows = await tx.all(
        "SELECT t.id AS task_id, t.project_id, coalesce((SELECT max(c.at)"  # noqa: S608
        "    FROM work.change c WHERE c.org_id = t.org_id AND c.task_id = t.id"
        "      AND c.field = 'waits_for_client'), t.created_at) AS since"
        f" {_TASKS} AND t.waits_for_client AND {_OPEN}",
        org=org_of(tx), ids=list(ids),
    )  # fmt: skip
    return [read(Turn, r) for r in rows]


async def without_lead(tx: Tx) -> int:
    """How many go on with nobody to lead them. Administrators may let themselves in to these,
    private or not, so they may know of them."""
    found: int = await tx.value(
        f"SELECT count(*) FROM work.project p WHERE p.org_id = :org AND {_GOING_ON}"  # noqa: S608
        " AND NOT EXISTS (SELECT FROM work.project_member m WHERE m.org_id = p.org_id"
        "   AND m.project_id = p.id AND m.role = 'lead')",
        org=org_of(tx),
    )
    return found
