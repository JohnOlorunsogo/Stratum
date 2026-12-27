"""Deleted tasks. A task goes with its subtasks and comes back with them, for 30 days."""

from collections.abc import Mapping
from datetime import datetime
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from core.kit import audit, events
from core.kit.db import Database, Module, Tx
from core.kit.errors import Problem, not_found
from core.kit.events import EventData
from core.work import dependencies, history, tasks, tell
from core.work.base import hold, org_of, read
from core.work.happenings import PROJECT_PURGED, TASK_PURGED, TASK_RESTORED, TASK_TRASHED
from core.work.history import Changed
from core.work.lifecycle import KEPT
from core.work.tasks import Rights, TaskDetail


class Trashed(BaseModel):
    id: UUID
    number: int
    title: str
    subtasks: int
    deleted_at: datetime
    deleted_by: UUID


async def put(tx: Tx, rights: Rights, project_id: UUID, task_id: UUID) -> datetime:
    """Returns when, which tells this time apart from any later one."""
    await hold(tx, project_id)
    going = await tx.all(
        "WITH RECURSIVE down AS ("
        "   SELECT id, created_by, version FROM work.task"
        "   WHERE org_id = :org AND project_id = :p AND id = :id AND deleted_at IS NULL"
        "   UNION ALL SELECT t.id, t.created_by, t.version FROM work.task t JOIN down"
        "     ON t.org_id = :org AND t.project_id = :p AND t.parent_id = down.id"
        "   WHERE t.deleted_at IS NULL)"
        " SELECT id, created_by FROM down",
        org=org_of(tx), p=project_id, id=task_id,
    )  # fmt: skip
    if not going:
        raise not_found()
    if not rights.any_task and any(r.created_by != tx.user_id for r in going):
        raise Problem(
            403, "not_allowed", "You can only delete tasks that you created, subtasks included"
        )
    saved = await tx.all(
        # Read once, so they all share a moment, and after the wait for the project: something put
        # in the trash later must never seem older
        "UPDATE work.task SET deleted_at = (SELECT clock_timestamp()), deleted_by = :by,"
        " trashed_with = :id, version = version + 1"
        " WHERE org_id = :org AND id = ANY(:ids) RETURNING id, version, deleted_at",
        org=org_of(tx), id=task_id, by=tx.user_id, ids=[r.id for r in going],
    )  # fmt: skip
    await tell.tasks(tx, TASK_TRASHED, project_id, [(r.id, r.version) for r in saved])
    await history.note_all(tx, [(project_id, r.id, Changed("trashed")) for r in saved])
    await audit.record(
        tx, "task.trashed", target=task_id, kind="task",
        project=str(project_id), subtasks=str(len(saved) - 1),
    )  # fmt: skip
    at: datetime = saved[0].deleted_at
    return at


async def project_of(tx: Tx, task_id: UUID) -> UUID:
    found: UUID | None = await tx.value(
        "SELECT t.project_id FROM work.task t JOIN work.project p"
        "   ON p.org_id = t.org_id AND p.id = t.project_id AND p.deleted_at IS NULL"
        " WHERE t.org_id = :org AND t.id = :id AND t.trashed_with = t.id",
        org=org_of(tx), id=task_id,
    )  # fmt: skip
    if found is None:
        raise not_found()
    return found


# Leads and managers see all of it, others what they put there themselves
_MINE = f"deleted_at > now() - interval '{KEPT}' AND (:any OR deleted_by = :me)"


async def restore(
    tx: Tx, rights: Rights, project_id: UUID, task_id: UUID, *, since: datetime | None = None
) -> TaskDetail:
    """With `since`, only if it is still in the trash from that time."""
    await hold(tx, project_id)
    saved = await tx.all(
        "UPDATE work.task SET deleted_at = NULL, deleted_by = NULL, trashed_with = NULL,"  # noqa: S608
        f" version = version + 1 WHERE org_id = :org AND project_id = :p AND {_MINE}"
        " AND trashed_with = :id"
        " AND (CAST(:since AS timestamptz) IS NULL OR deleted_at = CAST(:since AS timestamptz))"
        " RETURNING id, version, parent_id",
        org=org_of(tx), p=project_id, id=task_id, any=rights.any_task, me=tx.user_id,
        since=since,
    )  # fmt: skip
    if not saved:
        raise not_found()
    changes = [(project_id, r.id, Changed("restored")) for r in saved]
    parent_id = next(r.parent_id for r in saved if r.id == task_id)
    if parent_id is not None:
        try:
            await tasks.fits_under(tx, project_id, parent_id, task_id)
        except Problem:
            # What it was part of is gone, or sits too deep by now. It stands on its own
            old = await tasks.named(tx, parent_id)
            await tx.run(
                "UPDATE work.task SET parent_id = NULL WHERE org_id = :org AND id = :id",
                org=org_of(tx), id=task_id,
            )  # fmt: skip
            changes.append((project_id, task_id, Changed("parent_id", old, None)))
    await tell.tasks(tx, TASK_RESTORED, project_id, [(r.id, r.version) for r in saved])
    await history.note_all(tx, changes)
    await audit.record(tx, "task.restored", target=task_id, kind="task", project=str(project_id))
    task = await tasks.get(tx, task_id)
    assert task is not None  # noqa: S101
    return task


async def under_again(tx: Tx, project_id: UUID, whose: Mapping[UUID, TaskDetail]) -> None:
    """The parent of tasks in the trash left the project, and is back. `whose` names it for each."""
    for task_id, up in whose.items():
        try:
            await dependencies.refuse_circle_under(tx, project_id, task_id, up.id)
        except Problem:
            # Others were made to wait for each other meanwhile. It stays on its own
            continue
        if await tx.run(
            "UPDATE work.task SET parent_id = :up WHERE org_id = :org AND project_id = :p"
            " AND id = :id AND parent_id IS NULL AND deleted_at IS NOT NULL",
            org=org_of(tx), p=project_id, id=task_id, up=up.id,
        ):  # fmt: skip
            parent = await tasks.named(tx, up.id)
            await history.note(tx, project_id, task_id, [Changed("parent_id", None, parent)])


async def of_project(
    tx: Tx, rights: Rights, project_id: UUID, *, before: tuple[datetime, UUID] | None, limit: int
) -> list[Trashed]:
    """Newest first. Subtasks are counted with the task they went with."""
    rows = await tx.all(
        "SELECT id, number, title, deleted_at, deleted_by, (SELECT count(*) - 1 FROM work.task c"  # noqa: S608
        "   WHERE c.org_id = t.org_id AND c.project_id = t.project_id AND c.trashed_with = t.id"
        "   AND c.deleted_at IS NOT NULL) AS subtasks"
        f" FROM work.task t WHERE org_id = :org AND project_id = :p AND {_MINE}"
        " AND trashed_with = id AND (CAST(:at AS timestamptz) IS NULL"
        "      OR (deleted_at, id) < (CAST(:at AS timestamptz), CAST(:id AS uuid)))"
        " ORDER BY deleted_at DESC, id DESC LIMIT :limit",
        org=org_of(tx), p=project_id, any=rights.any_task, me=tx.user_id, limit=limit,
        at=before[0] if before else None, id=before[1] if before else None,
    )  # fmt: skip
    return [read(Trashed, r) for r in rows]


async def empty(engine: AsyncEngine, db: Database) -> int:
    """A daily job: removes for good what has been deleted for more than 30 days, with its history.
    Returns how much went, so the job runs again until nothing is left.

    The role it uses can reach only what has expired. Migration 0013 says how."""
    async with engine.begin() as conn:
        await conn.execute(text("SET LOCAL statement_timeout = '5min'"))
        project = (
            await conn.execute(
                text("SELECT org_id AS org, id AS p FROM work.project ORDER BY deleted_at LIMIT 1")
            )
        ).one_or_none()
        if project:
            # Also what its tasks did in other projects before they came here. A task that moved
            # away took its history along
            await conn.execute(
                text(
                    "DELETE FROM work.change WHERE org_id = :org AND"
                    " (task_id IS NULL AND project_id = :p OR task_id IN (SELECT id FROM work.task"
                    "   WHERE org_id = :org AND project_id = :p))"
                ),
                project._asdict(),
            )
            for table in (
                "project_update", "dependency", "baseline_item", "baseline", "task", "repeat",
                "label", "custom_field", "saved_view", "workflow_status", "project_member",
            ):  # fmt: skip
                await conn.execute(
                    text(f"DELETE FROM work.{table} WHERE org_id = :org AND project_id = :p"),  # noqa: S608
                    project._asdict(),
                )
            await conn.execute(
                text("DELETE FROM work.project WHERE org_id = :org AND id = :p"), project._asdict()
            )
            # Of its tasks nothing is said: whoever hears of this drops all of the project
            tx = Tx(conn, Module.WORK, project.org, None, db)
            await events.emit(
                tx, PROJECT_PURGED, subject=project.p, key=project.p, data=EventData(version=1)
            )
            return 1
        # Whole trees, the oldest first: a subtask can be in the trash longer than its parent
        roots = (
            await conn.execute(
                text(
                    "SELECT org_id AS org, project_id AS p, id FROM work.task"
                    " WHERE trashed_with = id AND deleted_at IS NOT NULL"
                    " ORDER BY deleted_at LIMIT 100"
                )
            )
        ).all()
        for r in roots:
            tree = (
                "FROM work.task WHERE org_id = :org AND project_id = :p AND trashed_with = :id"
                " AND deleted_at IS NOT NULL"
            )
            await conn.execute(
                text(
                    "DELETE FROM work.change WHERE org_id = :org AND task_id IN"  # noqa: S608
                    f" (SELECT id {tree})"
                ),
                r._asdict(),
            )
            gone = await conn.execute(text(f"DELETE {tree} RETURNING id"), r._asdict())
            await events.emit_many(
                Tx(conn, Module.WORK, r.org, None, db), TASK_PURGED, key=r.p,
                items=[(t.id, EventData(version=1)) for t in gone],
            )  # fmt: skip
        return len(roots)
