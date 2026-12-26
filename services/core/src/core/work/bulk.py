"""Changes to many tasks at once, and undoing them. Each task goes through the same rules as when it
is changed alone. One that may not or cannot be changed stays as it is, and the answer says why."""

import json
from collections.abc import Collection, Mapping, Sequence
from datetime import datetime, timedelta
from typing import Any, Literal, NamedTuple
from uuid import UUID

from pydantic import BaseModel, TypeAdapter
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from core.kit.db import Tx
from core.kit.errors import Problem, not_found
from core.work import moving, projects, tasks, trash
from core.work.base import Stale, columns, hold, org_of, read
from core.work.moving import Placed
from core.work.tasks import EDITABLE, Rights, Task, TaskDetail

MOST = 200
UNDO_FOR = timedelta(hours=24)

type Kind = Literal["edit", "move", "copy", "trash"]


class Skipped(BaseModel):
    """A task that stayed as it was. Without a number when it is not there any more."""

    task_id: UUID
    number: int | None = None
    title: str | None = None
    code: str
    detail: str


class Outcome(BaseModel):
    """`id` undoes it, for 24 hours. None when nothing changed."""

    id: UUID | None
    tasks: int
    skipped: list[Skipped]


class BulkChange(BaseModel):
    id: UUID
    kind: Kind
    project_id: UUID
    to_project_id: UUID | None
    at: datetime
    tasks: int


class Lists(NamedTuple):
    """People and labels to put on or take off, whatever else a task has."""

    add_contributor_ids: Collection[UUID] = ()
    remove_contributor_ids: Collection[UUID] = ()
    add_label_ids: Collection[UUID] = ()
    remove_label_ids: Collection[UUID] = ()


type Wanted = Mapping[UUID, int]

_GONE = ("gone", "This task is no longer in the project")
_NEWER = ("changed", "Someone else changed this task first")
_NOT_YOURS = ("not_allowed", "Your role does not allow this")


def _left(task: TaskDetail | UUID, why: tuple[str, str]) -> Skipped:
    code, detail = why
    if isinstance(task, UUID):
        return Skipped(task_id=task, code=code, detail=detail)
    return Skipped(
        task_id=task.id, number=task.number, title=task.title, code=code, detail=detail
    )  # fmt: skip


async def _pick(
    tx: Tx, project_id: UUID, wanted: Collection[UUID]
) -> tuple[dict[UUID, TaskDetail], list[Skipped]]:
    """Holds all of them, always in the same order, so two such changes cannot wait for each other.
    Hold the project before."""
    ids = {"org": org_of(tx), "p": project_id, "ids": sorted(wanted)}
    await tx.all(
        "SELECT id FROM work.task WHERE org_id = :org AND project_id = :p AND id = ANY(:ids)"
        " ORDER BY id FOR NO KEY UPDATE",
        **ids,
    )
    rows = await tx.all(
        f"SELECT {tasks.COLUMNS}, t.description{tasks.FROM}"
        " WHERE t.org_id = :org AND t.project_id = :p AND t.id = ANY(:ids)"
        " AND t.deleted_at IS NULL ORDER BY t.rank, t.id",
        **ids,
    )
    found = {r.id: read(TaskDetail, r) for r in rows}
    return found, [_left(i, _GONE) for i in wanted if i not in found]


async def _keep(
    tx: Tx, kind: Kind, project_id: UUID, count: int, steps: Sequence[dict[str, Any]],
    skipped: list[Skipped], to: UUID | None = None,
) -> Outcome:  # fmt: skip
    if not steps:
        return Outcome(id=None, tasks=count, skipped=skipped)
    change_id: UUID = await tx.value(
        "INSERT INTO work.bulk_change"
        " (org_id, project_id, to_project_id, kind, actor_id, tasks, steps)"
        " VALUES (:org, :p, :to, :kind, :by, :n, CAST(:steps AS jsonb)) RETURNING id",
        org=org_of(tx), p=project_id, to=to, kind=kind, by=tx.user_id, n=count,
        steps=json.dumps(steps),
    )  # fmt: skip
    return Outcome(id=change_id, tasks=count, skipped=skipped)


# --- edit -------------------------------------------------------------------

_FIELDS = (*(f for f in EDITABLE if f != "description"), "contributor_ids", "label_ids")


def _differences(before: TaskDetail, after: TaskDetail) -> dict[str, tuple[Any, Any]]:
    a, b = before.model_dump(mode="json"), after.model_dump(mode="json")
    out = {f: (a[f], b[f]) for f in _FIELDS if a[f] != b[f]}
    for key in {**a["custom"], **b["custom"]}:
        old, new = a["custom"].get(key), b["custom"].get(key)
        if old != new:
            out[f"custom.{key}"] = (old, new)
    return out


async def _change(
    tx: Tx, rights: Rights, task: TaskDetail, values: dict[str, Any], staff: Collection[UUID]
) -> TaskDetail | Skipped:
    assert tx.user_id is not None  # noqa: S101
    if not tasks.may_change(rights, tx.user_id, task, values):
        return _left(task, _NOT_YOURS)
    try:
        # What the database refuses for one task must not undo the others
        async with tx.conn.begin_nested():
            return await tasks.change(tx, task, task.version, values, staff)
    except Stale:
        return _left(task, _NEWER)
    except Problem as e:
        return _left(task, (e.code, e.title))


async def edit(
    tx: Tx, rights: Rights, project_id: UUID, wanted: Wanted, values: Mapping[str, Any],
    lists: Lists, staff: Collection[UUID],
) -> Outcome:  # fmt: skip
    await hold(tx, project_id)
    found, skipped = await _pick(tx, project_id, wanted)
    count, steps = 0, []
    for task in found.values():
        if task.version != wanted[task.id]:
            skipped.append(_left(task, _NEWER))
            continue
        new = dict(values)
        for field, add, remove in (
            ("contributor_ids", lists.add_contributor_ids, lists.remove_contributor_ids),
            ("label_ids", lists.add_label_ids, lists.remove_label_ids),
        ):
            if add or remove:
                new[field] = sorted((set(getattr(task, field)) | set(add)) - set(remove))
        after = await _change(tx, rights, task, new, staff)
        if isinstance(after, Skipped):
            skipped.append(after)
            continue
        count += 1
        if after.version != task.version:
            steps.append({"task": str(task.id), "fields": _differences(task, after)})
    return await _keep(tx, "edit", project_id, count, steps, skipped)


# --- trash ------------------------------------------------------------------


async def put_in_trash(tx: Tx, rights: Rights, project_id: UUID, wanted: Wanted) -> Outcome:
    await hold(tx, project_id)
    found, skipped = await _pick(tx, project_id, wanted)
    count, steps, going = 0, list[dict[str, Any]](), set[UUID]()
    # Parents first, so what goes along with them is not deleted a second time
    for task in await moving.trees(tx, project_id, found):
        if task.parent_id in going:
            going.add(task.id)
            continue
        if task.id not in found:
            continue
        if task.version != wanted[task.id]:
            skipped.append(_left(task, _NEWER))
            continue
        try:
            await trash.put(tx, rights, project_id, task.id)
        except Problem as e:
            skipped.append(_left(task, (e.code, e.title)))
            continue
        going.add(task.id)
        steps.append({"task": str(task.id)})
    count = sum(i in going for i in found)
    return await _keep(tx, "trash", project_id, count, steps, skipped)


# --- move and copy ----------------------------------------------------------


async def move(
    tx: Tx, project_id: UUID, wanted: Wanted, target_id: UUID, staff: Collection[UUID],
    statuses: Mapping[UUID, UUID],
) -> Outcome:  # fmt: skip
    """Subtasks go along. For people who may edit any task in both projects."""
    if target_id == project_id:
        raise Problem(422, "same_project", "The tasks are already in this project")
    for p in sorted((project_id, target_id)):
        await hold(tx, p, "UPDATE")
    found, skipped = await _pick(tx, project_id, wanted)
    ready = [i for i, t in found.items() if t.version == wanted[i]]
    skipped += [_left(t, _NEWER) for i, t in found.items() if i not in ready]
    going = await moving.trees(tx, project_id, ready)
    if not going:
        return await _keep(tx, "move", project_id, 0, [], skipped)
    to = await moving.translation(tx, project_id, target_id, staff, statuses)
    await moving.move(tx, going, to)
    steps = [
        {
            "task": str(t.id),
            "version": t.version + 1,
            "before": t.model_dump(
                mode="json",
                include={"parent_id", "number", "rank", "status_id", "owner_id",
                         "contributor_ids", "label_ids", "custom"},
            ),
        }
        for t in going
    ]  # fmt: skip
    return await _keep(tx, "move", project_id, len(going), steps, skipped, target_id)


async def copy(
    tx: Tx, rights: Rights, project_id: UUID, wanted: Wanted, target_id: UUID,
    staff: Collection[UUID], statuses: Mapping[UUID, UUID],
) -> Outcome:  # fmt: skip
    """Subtasks are copied too. `rights` and `staff` are those of the target. Without the right to
    assign work there, the copies belong to whoever makes them."""
    for p in sorted({project_id, target_id}):
        await hold(tx, p, archived_too=p != target_id)
    found, skipped = await _pick(tx, project_id, wanted)
    to = await moving.translation(tx, project_id, target_id, staff, statuses)
    copies: dict[UUID, UUID] = {}
    for task in await moving.trees(tx, project_id, found):
        values = to.values(task) | {
            f: getattr(task, f)
            for f in ("title", "description", "priority", "start_on", "due_on", "estimate_secs")
        }
        if not rights.any_task:
            values |= {"owner_id": tx.user_id, "contributor_ids": []}
        beside = copies.get(task.parent_id) if task.parent_id else None
        if target_id == project_id and beside is None:
            # On its own next to the first one, so it says what it is
            values |= {"title": f"Copy of {task.title}"[:500], "parent_id": task.parent_id}
        else:
            values["parent_id"] = beside
        copies[task.id] = (await tasks.create(tx, target_id, values, staff)).id
    steps = [{"task": str(i), "version": 1} for i in copies.values()]
    return await _keep(tx, "copy", project_id, len(copies), steps, skipped, target_id)


# --- undo -------------------------------------------------------------------


_CHANGE = columns(BulkChange)


async def recent(tx: Tx, project_id: UUID) -> list[BulkChange]:
    """What this person can still undo here, newest first."""
    rows = await tx.all(
        f"SELECT {_CHANGE} FROM work.bulk_change WHERE org_id = :org AND actor_id = :me"  # noqa: S608
        " AND project_id = :p AND undone_at IS NULL AND at > now() - CAST(:for AS interval)"
        " ORDER BY at DESC LIMIT 20",
        **{"for": UNDO_FOR}, org=org_of(tx), me=tx.user_id, p=project_id,
    )  # fmt: skip
    return [read(BulkChange, r) for r in rows]


async def mine(tx: Tx, change_id: UUID) -> BulkChange:
    """Nobody learns of anyone else's."""
    row = await tx.one(
        f"SELECT {_CHANGE} FROM work.bulk_change WHERE org_id = :org AND id = :id"  # noqa: S608
        " AND actor_id = :me",
        org=org_of(tx), id=change_id, me=tx.user_id,
    )  # fmt: skip
    if row is None:
        raise not_found()
    return read(BulkChange, row)


async def _claim(tx: Tx, change_id: UUID) -> list[dict[str, Any]]:
    steps: list[dict[str, Any]] | None = await tx.value(
        "UPDATE work.bulk_change SET undone_at = now() WHERE org_id = :org AND id = :id"
        " AND actor_id = :me AND undone_at IS NULL AND at > now() - CAST(:for AS interval)"
        " RETURNING steps",
        **{"for": UNDO_FOR}, org=org_of(tx), id=change_id, me=tx.user_id,
    )  # fmt: skip
    if steps is None:
        raise Problem(409, "cannot_undo", "This was already undone, or is more than a day old")
    return steps


async def undo_edit(tx: Tx, rights: Rights, change: BulkChange, staff: Collection[UUID]) -> Outcome:
    """Puts back each value that nobody has changed since."""
    await hold(tx, change.project_id)
    steps = await _claim(tx, change.id)
    fields = {UUID(s["task"]): s["fields"] for s in steps}
    found, skipped = await _pick(tx, change.project_id, fields)
    count = 0
    for task in found.values():
        now = task.model_dump(mode="json")
        values: dict[str, Any] = {}
        newer = False
        for field, (before, after) in fields[task.id].items():
            kind, _, key = field.partition(".")
            if (now["custom"].get(key) if key else now[field]) != after:
                newer = True
            elif key:
                values.setdefault(kind, {})[UUID(key)] = before
            else:
                values[field] = _typed(field, before)
        if newer:
            skipped.append(_left(task, _NEWER))
        if values:
            result = await _change(tx, rights, task, values, staff)
            if isinstance(result, Skipped):
                skipped.append(result)
            else:
                count += 1
    return Outcome(id=None, tasks=count, skipped=skipped)


_TYPES = {
    f: TypeAdapter[Any](TaskDetail.__annotations__.get(f) or Task.__annotations__[f])
    for f in (*_FIELDS, "custom", "number", "rank")
}


def _typed(field: str, value: Any) -> Any:
    """As a request would bring it."""
    return _TYPES[field].validate_python(value)


async def undo_trash(tx: Tx, rights: Rights, change: BulkChange) -> Outcome:
    await hold(tx, change.project_id)
    skipped, count = [], 0
    for step in await _claim(tx, change.id):
        task_id = UUID(step["task"])
        try:
            await trash.restore(tx, rights, change.project_id, task_id)
            count += 1
        except Problem:
            skipped.append(_left(task_id, ("gone", "This task is no longer in the trash")))
    return Outcome(id=None, tasks=count, skipped=skipped)


async def undo_copy(tx: Tx, rights: Rights, change: BulkChange) -> Outcome:
    """Deletes the copies, except where someone has worked on them since."""
    assert change.to_project_id is not None  # noqa: S101
    await hold(tx, change.to_project_id)
    wanted = {UUID(s["task"]): s["version"] for s in await _claim(tx, change.id)}
    found, skipped = await _pick(tx, change.to_project_id, wanted)
    tree = await moving.trees(tx, change.to_project_id, found)
    # A copy stays when anything under it is new or changed
    stays = {t.id for t in tree if wanted.get(t.id) != t.version}
    for task in reversed(tree):
        if task.id in stays and task.parent_id:
            stays.add(task.parent_id)
    skipped += [_left(t, _NEWER) for t in tree if t.id in stays and t.id in wanted]
    count, gone = 0, set[UUID]()
    for task in tree:
        if task.id in stays:
            continue
        if task.parent_id not in gone:
            await trash.put(tx, rights, change.to_project_id, task.id)
        gone.add(task.id)
        count += 1
    return Outcome(id=None, tasks=count, skipped=skipped)


async def undo_move(tx: Tx, change: BulkChange, staff: Collection[UUID]) -> Outcome:
    """Takes them back with what they had, under their old numbers. One that was changed since stays
    where it is, and so does everything that belongs to it."""
    assert change.to_project_id is not None  # noqa: S101
    for p in sorted((change.project_id, change.to_project_id)):
        await hold(tx, p, "UPDATE")
    steps = {UUID(s["task"]): s for s in await _claim(tx, change.id)}
    found, skipped = await _pick(tx, change.to_project_id, steps)
    tree = await moving.trees(tx, change.to_project_id, found)
    top: dict[UUID, UUID] = {}
    for t in tree:
        top[t.id] = top.get(t.parent_id, t.id) if t.parent_id else t.id
    stays = {top[t.id] for t in tree if t.id not in steps or steps[t.id]["version"] != t.version}
    skipped += [_left(t, _NEWER) for t in tree if top[t.id] in stays and t.id in steps]
    going = [t for t in tree if top[t.id] not in stays]
    if not going:
        return Outcome(id=None, tasks=0, skipped=skipped)
    back = await projects.get(tx, change.project_id)
    if back is None:
        raise not_found()
    places = [_back(t, steps[t.id]["before"], back, staff) for t in going]
    taken = {
        r.rank
        for r in await tx.all(
            "SELECT rank FROM work.task WHERE org_id = :org AND project_id = :p"
            " AND rank = ANY(:ranks)",
            org=org_of(tx), p=back.id, ranks=[p.rank for p in places],
        )
    }  # fmt: skip
    ids = {t.id for t in going}
    for n, place in enumerate(places):
        if place.rank in taken:
            # Another took its place meanwhile. Right after that one
            places[n] = place = place._replace(rank=place.rank + "h")
        if place.parent_id and place.parent_id not in ids:
            # It was under a task that never left
            try:
                await tasks.fits_under(tx, back.id, place.parent_id, None)
            except Problem:
                places[n] = place._replace(parent_id=None)
    there = await projects.get(tx, change.to_project_id)
    assert there is not None  # noqa: S101
    await moving.relocate(tx, going, there, back, places)
    return Outcome(id=None, tasks=len(going), skipped=skipped)


def _back(
    task: TaskDetail, before: Mapping[str, Any], project: projects.ProjectDetail,
    staff: Collection[UUID],
) -> Placed:  # fmt: skip
    """What it had, as far as the project still has it."""
    old = {f: _typed(f, before[f]) for f in before}
    statuses = {s.id for s in project.statuses}
    fields = {str(f.id): f for f in project.fields}
    custom = {}
    for key, value in old["custom"].items():
        field = fields.get(key)
        if field is None:
            continue
        if field.kind == "choice" and value not in {str(c.id) for c in field.choices}:
            continue
        custom[key] = value
    first = next(s for s in project.statuses if s.category in ("backlog", "ready", "active"))
    return Placed(
        task.id,
        old["parent_id"],
        old["number"],
        old["rank"],
        {
            "status_id": old["status_id"] if old["status_id"] in statuses else first.id,
            "owner_id": old["owner_id"] if old["owner_id"] in staff else None,
            "contributor_ids": [c for c in old["contributor_ids"] if c in staff],
            "label_ids": [i for i in old["label_ids"] if i in {x.id for x in project.labels}],
            "custom": custom,
        },
    )


async def forget_old(engine: AsyncEngine) -> int:
    """A job: nothing can be undone after a day."""
    async with engine.begin() as conn:
        # The role it uses can reach only what is too old
        done = await conn.execute(text("DELETE FROM work.bulk_change"))
        return done.rowcount
