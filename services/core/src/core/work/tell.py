"""Announces what happened to tasks, and to whose work."""

from collections.abc import Collection, Sequence
from uuid import UUID

from core.kit import events
from core.kit.db import Tx
from core.kit.events import EventType
from core.work.base import org_of
from core.work.happenings import TaskData


async def tasks(
    tx: Tx, kind: EventType[TaskData], project_id: UUID, saved: Sequence[tuple[UUID, int]],
    *, changed: Sequence[str] = (), before: Collection[UUID | None] = (),
) -> None:  # fmt: skip
    """`saved` holds each task with its new version. Call it when everything about them is saved.
    `before` names people who had them until now, and may not any more."""
    if not saved:
        return
    now = {
        r.id: {r.owner_id, *r.helpers}
        for r in await tx.all(
            "SELECT id, owner_id, ARRAY(SELECT c.user_id FROM work.task_contributor c"
            "   WHERE c.org_id = t.org_id AND c.task_id = t.id) AS helpers"
            " FROM work.task t WHERE org_id = :org AND id = ANY(:ids)",
            org=org_of(tx), ids=[task_id for task_id, _ in saved],
        )
    }  # fmt: skip
    await events.emit_many(
        tx, kind, key=project_id,
        items=[
            (
                task_id,
                TaskData(
                    version=version, changed=list(changed),
                    people=sorted(p for p in now[task_id] | set(before) if p is not None),
                ),
            )
            for task_id, version in saved
        ],
    )  # fmt: skip
