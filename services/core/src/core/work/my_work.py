"""One person's open tasks across all their projects."""

from collections.abc import Collection
from datetime import date
from uuid import UUID

from core.kit.db import Tx
from core.work import tasks
from core.work.base import org_of, read
from core.work.projects import MAY_SEE, Status
from core.work.tasks import Task

type Place = tuple[str, int, UUID]


class WorkItem(Task):
    project_code: str
    project_name: str
    status: Status


def place(item: WorkItem) -> Place:
    """Where it stands in the list: by due date, then priority."""
    return (item.due_on.isoformat() if item.due_on else "infinity", item.priority, item.id)


def due(raw: str) -> str:
    return raw if raw == "infinity" else date.fromisoformat(raw).isoformat()


_MINE = (
    " AND t.id IN (SELECT id FROM work.task"
    "     WHERE org_id = :org AND owner_id = :person AND deleted_at IS NULL"
    "   UNION SELECT task_id FROM work.task_contributor WHERE org_id = :org AND user_id = :person)"
)
_NEEDS_OWNER = (
    " AND t.owner_id IS NULL AND EXISTS (SELECT FROM work.project_member m"
    "   WHERE m.org_id = p.org_id AND m.project_id = p.id AND m.role IN ('lead', 'manager')"
    "   AND ((m.principal_kind = 'user' AND m.principal_id = :person)"
    "     OR (m.principal_kind = 'team' AND m.principal_id = ANY(:teams))))"
)


async def candidates(
    tx: Tx, *, needs_owner: bool, teams: Collection[UUID], open_too: bool,
    after: Place | None, limit: int,
) -> list[WorkItem]:  # fmt: skip
    """Open tasks this person owns or helps with. Or those without an owner, in projects they lead
    or manage. Ask the permission engine before showing any."""
    rows = await tx.all(
        f"SELECT {tasks.COLUMNS}, p.code AS project_code, p.name AS project_name,"
        " jsonb_build_object('id', w.id, 'name', w.name, 'category', w.category) AS status"
        f"{tasks.FROM}"
        " JOIN work.project p ON p.org_id = t.org_id AND p.id = t.project_id"
        "   AND p.deleted_at IS NULL AND p.archived_at IS NULL"
        " JOIN work.workflow_status w ON w.org_id = t.org_id AND w.id = t.status_id"
        "   AND w.category NOT IN ('done', 'cancelled')"
        f" WHERE t.org_id = :org AND t.deleted_at IS NULL AND {MAY_SEE}"
        f"{_NEEDS_OWNER if needs_owner else _MINE}"
        " AND (CAST(:due AS date) IS NULL OR (coalesce(t.due_on, 'infinity'), t.priority, t.id)"
        "      > (CAST(:due AS date), CAST(:priority AS smallint), CAST(:id AS uuid)))"
        " ORDER BY coalesce(t.due_on, 'infinity'), t.priority, t.id LIMIT :limit",
        org=org_of(tx), person=tx.user_id, teams=list(teams), open=open_too, limit=limit,
        due=after[0] if after else None, priority=after[1] if after else None,
        id=after[2] if after else None,
    )  # fmt: skip
    return [read(WorkItem, r) for r in rows]
