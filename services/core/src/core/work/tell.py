"""Announces what happened to tasks, and to whose work."""

from collections.abc import Collection, Sequence
from uuid import UUID

from core.kit import events
from core.kit.db import Tx
from core.kit.events import EventType
from core.work.base import org_of
from core.work.happenings import TASK_CREATED, TASK_RESTORED, TASK_TRASHED, TaskData


async def tasks(
    tx: Tx, kind: EventType[TaskData], project_id: UUID, saved: Sequence[tuple[UUID, int]],
    *, changed: Sequence[str] = (), before: Collection[UUID | None] = (),
    given_to: Collection[UUID] = (),
) -> None:  # fmt: skip
    """`saved` holds each task with its new version. Call it when everything about them is saved.
    `before` names people who had them until now, and may not any more. `given_to` got them with
    this change; everyone on a new task did."""
    if not saved:
        return
    ids = [task_id for task_id, _ in saved]
    # Whether others can begin depends on where this one stands
    waiting: dict[UUID, set[UUID]] = {}
    if kind in (TASK_TRASHED, TASK_RESTORED) or "status_id" in changed:
        for r in await tx.all(
            "SELECT before_id, after_id FROM work.dependency"
            " WHERE org_id = :org AND before_id = ANY(:ids)",
            org=org_of(tx), ids=ids,
        ):  # fmt: skip
            waiting.setdefault(r.before_id, set()).add(r.after_id)
    now = await _people(tx, {*ids, *(t for after in waiting.values() for t in after)})
    affected = {
        t: set(before).union(now.get(t, ()), *(now.get(a, ()) for a in waiting.get(t, ())))
        for t in ids
    }
    await events.emit_many(
        tx, kind, key=project_id,
        items=[
            (
                task_id,
                TaskData(
                    version=version, changed=list(changed),
                    people=sorted(p for p in affected[task_id] if p is not None),
                    given_to=sorted(
                        now.get(task_id, ()) if kind is TASK_CREATED else set(given_to)
                    ),
                ),
            )
            for task_id, version in saved
        ],
    )  # fmt: skip


async def whose(tx: Tx, tasks: Collection[UUID]) -> list[UUID]:
    """Everyone who does these."""
    return sorted(set().union(*(await _people(tx, tasks)).values()))


async def _people(tx: Tx, tasks: Collection[UUID]) -> dict[UUID, set[UUID]]:
    if not tasks:
        return {}
    return {
        r.id: {p for p in (r.owner_id, *r.helpers) if p is not None}
        for r in await tx.all(
            "SELECT id, owner_id, ARRAY(SELECT c.user_id FROM work.task_contributor c"
            "   WHERE c.org_id = t.org_id AND c.task_id = t.id) AS helpers"
            " FROM work.task t WHERE org_id = :org AND id = ANY(:ids)",
            org=org_of(tx), ids=list(tasks),
        )
    }  # fmt: skip
