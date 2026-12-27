"""One person's open tasks across all their projects."""

from collections.abc import Collection
from datetime import date
from uuid import UUID

from pydantic import BaseModel

from core.kit.db import Tx
from core.work import tasks
from core.work.base import org_of, read
from core.work.projects import MAY_SEE, Status
from core.work.tasks import Task

type Place = tuple[str, int, UUID]


class Waited(BaseModel):
    id: UUID
    number: int
    title: str


class WorkItem(Task):
    project_code: str
    project_name: str
    status: Status
    # Open tasks that have to start or finish before this one can start
    waits_for: list[Waited]


def place(item: WorkItem) -> Place:
    """Where it stands in the list: by due date, then priority."""
    return (item.due_on.isoformat() if item.due_on else "infinity", item.priority, item.id)


def priority(raw: int) -> int:
    if raw not in range(4):
        raise ValueError
    return int(raw)


def due(raw: str) -> str:
    return raw if raw == "infinity" else date.fromisoformat(raw).isoformat()


_PLACE = "t.id, t.project_id, t.status_id, t.due_on, t.priority"
_MINE = (
    f"SELECT {_PLACE} FROM work.task t"  # noqa: S608
    " WHERE t.org_id = :org AND t.owner_id = :person AND t.deleted_at IS NULL"
    f" UNION ALL SELECT {_PLACE} FROM work.task_contributor c"
    "   JOIN work.task t ON t.org_id = c.org_id AND t.id = c.task_id"
    "     AND t.owner_id IS DISTINCT FROM c.user_id"
    " WHERE c.org_id = :org AND c.user_id = :person AND t.deleted_at IS NULL"
)
_NEEDS_OWNER = (
    f"SELECT {_PLACE} FROM work.task t"  # noqa: S608
    " WHERE t.org_id = :org AND t.owner_id IS NULL AND t.deleted_at IS NULL"
    " AND t.project_id IN (SELECT m.project_id FROM work.project_member m"
    "   WHERE m.org_id = :org AND m.role IN ('lead', 'manager')"
    "   AND ((m.principal_kind = 'user' AND m.principal_id = :person)"
    "     OR (m.principal_kind = 'team' AND m.principal_id = ANY(:teams))))"
)


# Only what holds back its start, and only while it has not started. A start waits for a start until
# the other is under way
_WAITS_FOR = (
    "SELECT coalesce(jsonb_agg(jsonb_build_object("
    "   'id', b.id, 'number', b.number, 'title', b.title) ORDER BY b.number), '[]')"
    " FROM work.dependency d"
    " JOIN work.task b ON b.org_id = d.org_id AND b.id = d.before_id AND b.deleted_at IS NULL"
    " JOIN work.workflow_status bw ON bw.org_id = b.org_id AND bw.id = b.status_id"
    " WHERE d.org_id = t.org_id AND d.after_id = t.id AND w.category IN ('backlog', 'ready')"
    "   AND ((d.kind = 'FS' AND bw.category NOT IN ('done', 'cancelled'))"
    "     OR (d.kind = 'SS' AND bw.category IN ('backlog', 'ready')))"
)


async def candidates(
    tx: Tx, *, needs_owner: bool, teams: Collection[UUID], open_too: bool,
    after: Place | None, limit: int,
) -> list[WorkItem]:  # fmt: skip
    """Open tasks this person owns or helps with. Or those without an owner, in projects they lead
    or manage. Ask the permission engine before showing any."""
    # In three steps, so there is one way to run it: whose tasks, which of them come next, and only
    # then all about those. Left to choose, the database read the whole organization for each task
    # when thousands had just arrived and its statistics were behind
    rows = await tx.all(
        f"WITH mine AS MATERIALIZED ({_NEEDS_OWNER if needs_owner else _MINE}),"  # noqa: S608
        " next AS MATERIALIZED ("
        "   SELECT t.id FROM mine t"
        "   JOIN work.project p ON p.org_id = :org AND p.id = t.project_id"
        "     AND p.deleted_at IS NULL AND p.archived_at IS NULL"
        "   JOIN work.workflow_status w ON w.org_id = :org AND w.id = t.status_id"
        "     AND w.category NOT IN ('done', 'cancelled')"
        f"  WHERE {MAY_SEE}"
        "   AND (CAST(:due AS date) IS NULL OR (coalesce(t.due_on, 'infinity'), t.priority, t.id)"
        "        > (CAST(:due AS date), CAST(:priority AS smallint), CAST(:id AS uuid)))"
        "   ORDER BY coalesce(t.due_on, 'infinity'), t.priority, t.id LIMIT :limit)"
        f" SELECT {tasks.COLUMNS}, p.code AS project_code, p.name AS project_name,"
        " jsonb_build_object('id', w.id, 'name', w.name, 'category', w.category) AS status,"
        f" ({_WAITS_FOR}) AS waits_for"
        f"{tasks.FROM} JOIN next ON next.id = t.id"
        " JOIN work.project p ON p.org_id = t.org_id AND p.id = t.project_id"
        " JOIN work.workflow_status w ON w.org_id = t.org_id AND w.id = t.status_id"
        " WHERE t.org_id = :org"
        " ORDER BY coalesce(t.due_on, 'infinity'), t.priority, t.id",
        org=org_of(tx), person=tx.user_id, teams=list(teams), open=open_too, limit=limit,
        due=after[0] if after else None, priority=after[1] if after else None,
        id=after[2] if after else None,
    )  # fmt: skip
    return [read(WorkItem, r) for r in rows]
