"""Tasks. Every change goes through `create` or `change`, so none misses its rules or history."""

from datetime import date, datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy.exc import IntegrityError

from core.kit import events
from core.kit.db import Tx
from core.kit.errors import Problem, not_found
from core.kit.events import EventData
from core.kit.rank import after_last
from core.work import history
from core.work.base import Stale, columns, org_of, read
from core.work.happenings import TASK_CHANGED, TASK_CREATED
from core.work.history import Changed
from core.work.projects import Status


class Task(BaseModel):
    id: UUID
    project_id: UUID
    number: int
    title: str
    status_id: UUID
    priority: int
    owner_id: UUID | None
    start_on: date | None
    due_on: date | None
    estimate_secs: int | None
    rank: str
    created_by: UUID
    completed_at: datetime | None
    version: int


_TASK = columns(Task)


async def _status(tx: Tx, project_id: UUID, status_id: UUID) -> Status:
    row = await tx.one(
        "SELECT id, name, category FROM work.workflow_status WHERE project_id = :p AND id = :s",
        p=project_id, s=status_id,
    )  # fmt: skip
    if row is None:
        raise Problem(422, "unknown_status", "The project has no such status")
    return read(Status, row)


async def _check_owner(tx: Tx, project_id: UUID, owner_id: UUID) -> None:
    """The accountable owner must be on the project, and a client never owns internal work."""
    if not await tx.value(
        "SELECT true FROM work.project_member WHERE project_id = :p"
        " AND principal_kind = 'user' AND principal_id = :u AND role <> 'client'",
        p=project_id, u=owner_id,
    ):  # fmt: skip
        raise Problem(422, "owner_not_on_project", "The owner must be a member of the project")


def _dates(e: IntegrityError) -> Problem | None:
    if "dates_in_order" in str(e.orig):
        return Problem(422, "dates_out_of_order", "The due date is before the start date")
    return None


async def create(tx: Tx, project_id: UUID, values: dict[str, Any]) -> Task:
    # Locks the project row, so numbers, ranks and event order all agree
    number = await tx.value(
        "UPDATE work.project SET next_task_number = next_task_number + 1"
        " WHERE id = :id AND deleted_at IS NULL RETURNING next_task_number - 1",
        id=project_id,
    )
    if number is None:
        raise not_found()
    if values.get("status_id") is None:
        values["status_id"] = await tx.value(
            "SELECT id FROM work.workflow_status WHERE project_id = :p ORDER BY position LIMIT 1",
            p=project_id,
        )
    status = await _status(tx, project_id, values["status_id"])
    if values.get("owner_id") is not None:
        await _check_owner(tx, project_id, values["owner_id"])
    last = await tx.value(
        "SELECT rank FROM work.task WHERE project_id = :p AND deleted_at IS NULL"
        " ORDER BY rank DESC, id DESC LIMIT 1",
        p=project_id,
    )
    try:
        row = await tx.one(
            "INSERT INTO work.task (org_id, project_id, number, title, status_id,"  # noqa: S608
            " priority, owner_id, start_on, due_on, estimate_secs, rank, created_by,"
            " completed_at) VALUES (:org, :project, :number, :title, :status_id, :priority,"
            " :owner_id, :start_on, :due_on, :estimate_secs, :rank, :by,"
            f" CASE WHEN :done THEN now() END) RETURNING {_TASK}",
            **values, org=org_of(tx), project=project_id, number=number, rank=after_last(last),
            by=tx.user_id, done=status.category == "done",
        )  # fmt: skip
    except IntegrityError as e:
        raise _dates(e) or e from e
    task = read(Task, row)
    await events.emit(tx, TASK_CREATED, subject=task.id, key=project_id, data=EventData(version=1))
    await history.note(tx, project_id, task.id, [Changed("created")])
    return task


async def get(tx: Tx, task_id: UUID) -> Task | None:
    row = await tx.one(
        f"SELECT {_TASK} FROM work.task WHERE id = :id AND deleted_at IS NULL",  # noqa: S608
        id=task_id,
    )
    return read(Task, row) if row else None


async def in_project(
    tx: Tx, project_id: UUID, *, after: tuple[str, UUID] | None, limit: int
) -> list[Task]:
    rows = await tx.all(
        f"SELECT {_TASK} FROM work.task"  # noqa: S608
        " WHERE org_id = :org AND project_id = :p AND deleted_at IS NULL"
        " AND (CAST(:rank AS text) IS NULL"
        '      OR (rank, id) > (CAST(:rank AS text) COLLATE "C", CAST(:id AS uuid)))'
        " ORDER BY rank, id LIMIT :limit",
        org=org_of(tx), p=project_id, limit=limit,
        rank=after[0] if after else None, id=after[1] if after else None,
    )  # fmt: skip
    return [read(Task, r) for r in rows]


# Column names come from this list, never from the request
EDITABLE = ("title", "status_id", "priority", "owner_id", "start_on", "due_on", "estimate_secs")


async def change(tx: Tx, task: Task, version: int, values: dict[str, Any]) -> Task:
    """Raises Stale when someone else changed the task first."""
    fields = [f for f in EDITABLE if f in values and values[f] != getattr(task, f)]
    if task.version != version:
        raise Stale(task, task.version)
    if not fields:
        return task
    sets = [f"{f} = :{f}" for f in fields]
    changes = [Changed(f, getattr(task, f), values[f]) for f in fields if f != "status_id"]
    if "status_id" in fields:
        status = await _status(tx, task.project_id, values["status_id"])
        sets.append(
            "completed_at = coalesce(completed_at, now())"
            if status.category == "done"
            else "completed_at = NULL"
        )
        before = await _status(tx, task.project_id, task.status_id)
        # With its name, because a status can be renamed or removed later
        changes.append(Changed("status_id", before.model_dump(), status.model_dump()))
    if "owner_id" in fields and values["owner_id"] is not None:
        await _check_owner(tx, task.project_id, values["owner_id"])
    try:
        row = await tx.one(
            f"UPDATE work.task SET {', '.join(sets)}, version = version + 1"  # noqa: S608
            " WHERE id = :id AND version = :version AND deleted_at IS NULL"
            f" RETURNING {_TASK}",
            **{f: values[f] for f in fields}, id=task.id, version=version,
        )  # fmt: skip
    except IntegrityError as e:
        raise _dates(e) or e from e
    if row is None:
        # Changed between our read and our write
        current = await get(tx, task.id)
        if current is None:
            raise not_found()
        raise Stale(current, current.version)
    new = read(Task, row)
    await events.emit(
        tx, TASK_CHANGED, subject=task.id, key=task.project_id,
        data=EventData(version=new.version, changed=fields),
    )  # fmt: skip
    await history.note(tx, task.project_id, task.id, changes)
    return new
