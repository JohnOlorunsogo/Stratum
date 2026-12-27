"""What was planned when a project started, to compare the plan with."""

from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel

from core.kit.db import Tx
from core.work import touch
from core.work.base import org_of, read
from core.work.history import Changed


class BaselineItem(BaseModel):
    task_id: UUID
    start_on: date | None
    due_on: date | None
    estimate_secs: int | None


class Baseline(BaseModel):
    """What was planned when the project started."""

    id: UUID
    created_at: datetime
    created_by: UUID | None
    items: list[BaselineItem]


async def of_project(tx: Tx, project_id: UUID) -> Baseline | None:
    row = await tx.one(
        "SELECT b.id, b.created_at, b.created_by, coalesce((SELECT jsonb_agg(jsonb_build_object("
        "   'task_id', i.task_id, 'start_on', i.start_on, 'due_on', i.due_on,"
        "   'estimate_secs', i.estimate_secs)) FROM work.baseline_item i"
        "   WHERE i.org_id = b.org_id AND i.baseline_id = b.id), '[]') AS items"
        " FROM work.baseline b WHERE b.org_id = :org AND b.project_id = :p"
        " ORDER BY b.created_at DESC LIMIT 1",
        org=org_of(tx), p=project_id,
    )  # fmt: skip
    return read(Baseline, row) if row else None


async def save(tx: Tx, project_id: UUID) -> bool:
    """What is planned now, to compare with from now on. False if there is one already: the first
    one stays. Hold the project before."""
    ids = {"org": org_of(tx), "p": project_id}
    if await tx.value(
        "SELECT true FROM work.baseline WHERE org_id = :org AND project_id = :p LIMIT 1", **ids
    ):
        return False
    baseline_id = await tx.value(
        "INSERT INTO work.baseline (org_id, project_id, created_by) VALUES (:org, :p, :by)"
        " RETURNING id",
        **ids, by=tx.user_id,
    )  # fmt: skip
    count = await tx.run(
        "INSERT INTO work.baseline_item"
        " (org_id, project_id, baseline_id, task_id, start_on, due_on, estimate_secs)"
        " SELECT t.org_id, t.project_id, :b, t.id, t.start_on, t.due_on, t.estimate_secs"
        " FROM work.task t JOIN work.workflow_status s ON s.org_id = t.org_id"
        "   AND s.project_id = t.project_id AND s.id = t.status_id AND s.category <> 'cancelled'"
        " WHERE t.org_id = :org AND t.project_id = :p AND t.deleted_at IS NULL",
        **ids, b=baseline_id,
    )  # fmt: skip
    await touch.project(tx, project_id, "baseline", Changed("baseline", None, {"tasks": count}))
    return True
