"""Tasks that wait for others."""

import json
from collections.abc import Collection, Mapping, Sequence
from typing import Any
from uuid import UUID

from pydantic import BaseModel

from core.kit import events
from core.kit.db import Tx
from core.kit.errors import Problem, not_found
from core.work import history, tell
from core.work.base import hold, org_of, read
from core.work.happenings import PLAN_CHANGED, TaskData
from core.work.history import Changed
from core.work.schedule import Kind, Link, circle

# Of one task
MOST = 100


class Dependency(BaseModel):
    """`after_id` waits for `before_id`. FS is from its finish to the start of the other, and so
    on. The lag is in working days, and a lead when it is less than zero."""

    before_id: UUID
    after_id: UUID
    kind: Kind
    lag_days: int


def link(d: Dependency) -> Link:
    return Link(d.before_id, d.after_id, d.kind, d.lag_days)


async def told(tx: Tx, project_id: UUID, changed: str, waiting: Collection[UUID] = ()) -> None:
    """Something about the plan changed that is no part of any one task. `waiting` are the tasks
    that now wait for something else."""
    await events.emit(
        tx, PLAN_CHANGED, subject=project_id, key=project_id,
        data=TaskData(version=1, changed=[changed], people=await tell.whose(tx, waiting)),
    )  # fmt: skip


async def of_project(tx: Tx, project_id: UUID, *, trashed_too: bool = False) -> list[Dependency]:
    rows = await tx.all(
        "SELECT before_id, after_id, kind, lag_days FROM work.dependency d"
        " WHERE org_id = :org AND project_id = :p AND (:all OR NOT EXISTS ("
        "   SELECT FROM work.task t WHERE t.org_id = d.org_id AND t.id IN (d.before_id, d.after_id)"
        "   AND t.deleted_at IS NOT NULL))",
        org=org_of(tx), p=project_id, all=trashed_too,
    )  # fmt: skip
    return [read(Dependency, r) for r in rows]


async def put(tx: Tx, project_id: UUID, new: Dependency) -> Dependency:
    """Adds it, or changes the one between these two."""
    await hold(tx, project_id)
    org = org_of(tx)
    tasks = {
        r.id: r
        for r in await tx.all(
            "SELECT id, number, title FROM work.task WHERE org_id = :org AND project_id = :p"
            " AND id = ANY(:ids) AND deleted_at IS NULL",
            org=org, p=project_id, ids=[new.before_id, new.after_id],
        )
    }  # fmt: skip
    if new.after_id not in tasks:
        raise not_found()
    if new.before_id not in tasks:
        raise Problem(422, "unknown_task", "The project has no such task")
    others = [
        d
        for d in await of_project(tx, project_id, trashed_too=True)
        if (d.before_id, d.after_id) != (new.before_id, new.after_id)
    ]
    if sum(d.after_id == new.after_id for d in others) >= MOST:
        raise Problem(422, "too_many_dependencies", f"A task waits for at most {MOST} others")
    await refuse_circle(tx, project_id, [*others, new])
    old = await tx.one(
        "SELECT before_id, after_id, kind, lag_days FROM work.dependency"
        " WHERE org_id = :org AND after_id = :after AND before_id = :before",
        org=org, after=new.after_id, before=new.before_id,
    )  # fmt: skip
    if old and read(Dependency, old) == new:
        return new
    await tx.run(
        "INSERT INTO work.dependency"
        " (org_id, project_id, before_id, after_id, kind, lag_days, created_by)"
        " VALUES (:org, :p, :before_id, :after_id, :kind, :lag_days, :by)"
        " ON CONFLICT (org_id, after_id, before_id)"
        " DO UPDATE SET kind = excluded.kind, lag_days = excluded.lag_days",
        **new.model_dump(), org=org, p=project_id, by=tx.user_id,
    )  # fmt: skip
    await _noted(tx, project_id, tasks, [(read(Dependency, old) if old else None, new)])
    return new


async def remove(tx: Tx, project_id: UUID, after_id: UUID, before_id: UUID) -> None:
    await hold(tx, project_id)
    old = await tx.one(
        "DELETE FROM work.dependency WHERE org_id = :org AND project_id = :p"
        " AND after_id = :after AND before_id = :before"
        " RETURNING before_id, after_id, kind, lag_days",
        org=org_of(tx), p=project_id, after=after_id, before=before_id,
    )  # fmt: skip
    if old is None:
        raise not_found()
    tasks = await _named(tx, [before_id, after_id])
    await _noted(tx, project_id, tasks, [(read(Dependency, old), None)])


async def _named(tx: Tx, tasks: Collection[UUID]) -> dict[UUID, Any]:
    rows = await tx.all(
        "SELECT id, number, title FROM work.task WHERE org_id = :org AND id = ANY(:ids)",
        org=org_of(tx), ids=list(tasks),
    )  # fmt: skip
    return {r.id: r for r in rows}


async def _noted(
    tx: Tx, project_id: UUID, tasks: Mapping[UUID, Any],
    changes: Sequence[tuple[Dependency | None, Dependency | None]],
) -> None:  # fmt: skip
    """In the history of both, each naming the other."""

    def said(d: Dependency | None, other: UUID) -> dict[str, Any] | None:
        t = tasks[other]
        return None if d is None else {
            "id": t.id, "number": t.number, "title": t.title, "kind": d.kind, "lag": d.lag_days,
        }  # fmt: skip

    notes: list[tuple[UUID, UUID | None, Changed]] = []
    for old, new in changes:
        either = new or old
        assert either is not None  # noqa: S101
        for task, field, other in (
            (either.after_id, "waits_for", either.before_id),
            (either.before_id, "holds_back", either.after_id),
        ):
            notes.append((project_id, task, Changed(field, said(old, other), said(new, other))))
    await history.note_all(tx, notes)
    await told(tx, project_id, "dependencies", {d.after_id for pair in changes for d in pair if d})


async def refuse_circle(
    tx: Tx, project_id: UUID, links: Sequence[Dependency], under: Mapping[UUID, UUID | None] = {}
) -> None:
    """`under` says of which tasks the parent is about to change. Those in the trash count too,
    so coming back cannot close a circle. Hold the project first."""
    if not links:
        return
    rows = await tx.all(
        "SELECT id, parent_id, number FROM work.task WHERE org_id = :org AND project_id = :p",
        org=org_of(tx), p=project_id,
    )  # fmt: skip
    parents = {r.id: r.parent_id for r in rows} | dict(under)
    found = circle(parents, [link(d) for d in links])
    if found:
        number = {r.id: r.number for r in rows}
        raise Problem(
            422, "circular_dependency", "These tasks would wait for each other",
            tasks=[number[t] for t in found],
        )  # fmt: skip


async def refuse_circle_under(tx: Tx, project_id: UUID, task_id: UUID, parent_id: UUID) -> None:
    links = await of_project(tx, project_id, trashed_too=True)
    await refuse_circle(tx, project_id, links, {task_id: parent_id})


# --- when tasks leave the project, or are copied ----------------------------


async def among(tx: Tx, tasks: Collection[UUID]) -> list[Dependency]:
    """Between these tasks."""
    rows = await tx.all(
        "SELECT before_id, after_id, kind, lag_days FROM work.dependency WHERE org_id = :org"
        " AND after_id = ANY(:ids) AND before_id = ANY(:ids)",
        org=org_of(tx), ids=list(tasks),
    )  # fmt: skip
    return [read(Dependency, r) for r in rows]


async def crossing(tx: Tx, tasks: Collection[UUID]) -> int:
    """How many there are between these tasks and others."""
    return int(
        await tx.value(
            "SELECT count(*) FROM work.dependency WHERE org_id = :org"
            " AND (after_id = ANY(:ids)) <> (before_id = ANY(:ids))",
            org=org_of(tx), ids=list(tasks),
        )
    )  # fmt: skip


async def take(
    tx: Tx, project_id: UUID, tasks: Collection[UUID]
) -> tuple[list[Dependency], list[Dependency]]:
    """Removes them all before these tasks leave the project. Returns those between them, which can
    come along, and those that end here."""
    rows = await tx.all(
        "DELETE FROM work.dependency WHERE org_id = :org"
        " AND (after_id = ANY(:ids) OR before_id = ANY(:ids))"
        " RETURNING before_id, after_id, kind, lag_days",
        org=org_of(tx), ids=list(tasks),
    )  # fmt: skip
    inner, cut = list[Dependency](), list[Dependency]()
    for r in rows:
        together = r.before_id in tasks and r.after_id in tasks
        (inner if together else cut).append(read(Dependency, r))
    if cut:
        ends = {i for d in cut for i in (d.before_id, d.after_id)}
        await _noted(tx, project_id, await _named(tx, ends), [(d, None) for d in cut])
    return inner, cut


async def drop_among(tx: Tx, project_id: UUID, tasks: Collection[UUID]) -> set[UUID]:
    """Ends those between these tasks. Returns the tasks that had one."""
    rows = await tx.all(
        "DELETE FROM work.dependency WHERE org_id = :org AND project_id = :p"
        " AND after_id = ANY(:ids) AND before_id = ANY(:ids)"
        " RETURNING before_id, after_id, kind, lag_days",
        org=org_of(tx), p=project_id, ids=list(tasks),
    )  # fmt: skip
    gone = [read(Dependency, r) for r in rows]
    ends = {i for d in gone for i in (d.before_id, d.after_id)}
    if gone:
        await _noted(tx, project_id, await _named(tx, ends), [(d, None) for d in gone])
    return ends


async def give(tx: Tx, project_id: UUID, links: Collection[Dependency]) -> None:
    """Adds them all. Check for circles first, unless these came from where there were none."""
    if not links:
        return
    await tx.run(
        "INSERT INTO work.dependency"
        " (org_id, project_id, before_id, after_id, kind, lag_days, created_by)"
        " SELECT :org, :p, n.before_id, n.after_id, n.kind, n.lag_days, :by"
        " FROM jsonb_to_recordset(CAST(:rows AS jsonb))"
        "   AS n(before_id uuid, after_id uuid, kind text, lag_days int)"
        # Only where both are still here
        " WHERE (SELECT count(*) FROM work.task t WHERE t.org_id = :org AND t.project_id = :p"
        "   AND t.id IN (n.before_id, n.after_id)) = 2"
        " ON CONFLICT DO NOTHING",
        org=org_of(tx), p=project_id, by=tx.user_id,
        rows=json.dumps([d.model_dump(mode="json") for d in links]),
    )  # fmt: skip
    await told(tx, project_id, "dependencies", {d.after_id for d in links})
