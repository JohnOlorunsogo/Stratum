"""Changes to many tasks at once, and undoing them. Each task goes through the same rules as when it
is changed alone. One that may not or cannot be changed stays as it is, and the answer says why."""

import json
from collections.abc import Collection, Mapping, Sequence
from datetime import date, datetime, timedelta
from typing import Any, Literal, NamedTuple
from uuid import UUID, uuid7

from pydantic import BaseModel, TypeAdapter
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from core.kit.db import Tx
from core.kit.errors import Problem, not_found
from core.work import dependencies, moving, plan, projects, repeats, tasks, trash
from core.work.base import Stale, columns, hold, org_of, read
from core.work.dependencies import Dependency
from core.work.fields import possible
from core.work.moving import Placed
from core.work.tasks import EDITABLE, Rights, Task, TaskDetail

MOST = 200
# Labels or contributors of one task
MOST_EACH = 50
UNDO_FOR = timedelta(hours=24)

type Kind = Literal["edit", "move", "copy", "trash", "plan"]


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
_PARTLY = ("partly", "Some of what this task had is gone from the project")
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
        full = None
        for field, add, remove in (
            ("contributor_ids", lists.add_contributor_ids, lists.remove_contributor_ids),
            ("label_ids", lists.add_label_ids, lists.remove_label_ids),
        ):
            if add or remove:
                had = getattr(task, field)
                new[field] = sorted((set(had) | set(add)) - set(remove))
                if len(new[field]) > max(MOST_EACH, len(had)):
                    full = field
        if full:
            what = "labels" if full == "label_ids" else "contributors"
            skipped.append(
                _left(task, (f"too_many_{what}", f"A task has at most {MOST_EACH} {what}"))
            )
            continue
        after = await _change(tx, rights, task, new, staff)
        if isinstance(after, Skipped):
            skipped.append(after)
            continue
        count += 1
        if after.version != task.version:
            steps.append(
                {"task": str(task.id), "fields": _differences(task, after), "done": _done(task)}
            )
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
            at = await trash.put(tx, rights, project_id, task.id)
        except Problem as e:
            skipped.append(_left(task, (e.code, e.title)))
            continue
        going.add(task.id)
        steps.append({"task": str(task.id), "at": at.isoformat()})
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
    behind, cut = await moving.move(tx, going, to)
    ids = {t.id for t in going}
    ended: dict[UUID, list[dict[str, Any]]] = {}
    for d in cut:
        ended.setdefault(d.after_id if d.after_id in ids else d.before_id, []).append(
            d.model_dump(mode="json")
        )
    steps = [
        {
            "task": str(t.id),
            "version": t.version + 1,
            "before": t.model_dump(
                mode="json",
                include={"parent_id", "number", "rank", "status_id", "owner_id",
                         "contributor_ids", "label_ids", "custom"},
            ),
            "done": _done(t),
            "links": ended.get(t.id, []),
            "behind": [str(child) for child, up in behind.items() if up == t.id],
            "repeat": str(t.repeat_id) if t.repeat_id else None,
            "gate": [t.needs_approval, t.approval],
        }
        for t in going
    ]  # fmt: skip
    return await _keep(tx, "move", project_id, len(going), steps, skipped, target_id)


_AS_IT_IS = ("description", "priority", "start_on", "due_on", "milestone", "estimate_secs", "role")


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
    known = {s.id: s for s in to.target.statuses}
    copies: dict[UUID, UUID] = {}
    ready = []
    for task in await moving.trees(tx, project_id, found):
        values = to.values(task)
        if not rights.any_task:
            values |= {"owner_id": tx.user_id, "contributor_ids": []}
        title, parent = task.title, copies.get(task.parent_id) if task.parent_id else None
        if target_id == project_id and parent is None:
            # On its own next to the first one, so it says what it is
            title, parent = f"Copy of {task.title}"[:500], task.parent_id
        copies[task.id] = uuid7()
        ready.append(
            tasks.Ready(
                id=copies[task.id], parent_id=parent, title=title,
                status=known[values.pop("status_id")], **values,
                **{f: getattr(task, f) for f in _AS_IT_IS},
            )
        )  # fmt: skip
    if ready:
        await tasks.create_many(tx, target_id, ready)
        along = [
            d.model_copy(
                update={"before_id": copies[d.before_id], "after_id": copies[d.after_id]}
            )
            for d in await dependencies.among(tx, list(copies))
        ]  # fmt: skip
        await dependencies.give(tx, target_id, along)
    steps = [{"task": str(i), "version": 1} for i in copies.values()]
    return await _keep(tx, "copy", project_id, len(copies), steps, skipped, target_id)


# --- plan -------------------------------------------------------------------


async def save_plan(tx: Tx, project_id: UUID, moves: Sequence[plan.Move], token: str) -> Outcome:
    before = await plan.save(tx, project_id, moves, token)
    after = {t.id: t for t in (await _pick(tx, project_id, [b.id for b in before]))[0].values()}
    steps = [
        {
            "task": str(b.id), "work_days": b.work_days,
            "before": [b.start_on and b.start_on.isoformat(), b.due_on and b.due_on.isoformat()],
            "after": [d and d.isoformat() for d in (after[b.id].start_on, after[b.id].due_on)],
        }
        for b in before
    ]  # fmt: skip
    return await _keep(tx, "plan", project_id, len(steps), steps, [])


async def undo_plan(tx: Tx, change: BulkChange) -> Outcome:
    """Back to the dates before, but not of a task that was given others since."""
    await hold(tx, change.project_id, "UPDATE")
    steps = {UUID(s["task"]): s for s in await _claim(tx, change.id)}
    found, skipped = await _pick(tx, change.project_id, steps)
    back = []
    for task in found.values():
        step = steps[task.id]
        if [d and d.isoformat() for d in (task.start_on, task.due_on)] != step["after"]:
            skipped.append(_left(task, _NEWER))
            continue
        start, due = (d and date.fromisoformat(d) for d in step["before"])
        back.append(tasks.Redated(task.id, start, due, step["work_days"]))
    await tasks.redate(tx, change.project_id, back)
    return Outcome(id=None, tasks=len(back), skipped=skipped)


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
    steps = {UUID(s["task"]): s for s in await _claim(tx, change.id)}
    project = await projects.get(tx, change.project_id)
    assert project is not None  # noqa: S101
    found, skipped = await _pick(tx, change.project_id, steps)
    count = 0
    again: list[dict[str, Any]] = []
    for task in found.values():
        now = task.model_dump(mode="json")
        values: dict[str, Any] = {}
        newer = False
        for field, (before, after) in steps[task.id]["fields"].items():
            kind, _, key = field.partition(".")
            if (now["custom"].get(key) if key else now[field]) != after:
                newer = True
            elif key:
                values.setdefault(kind, {})[key] = before
            else:
                values[field] = before
        wanted = {f: _typed(f, v) for f, v in values.items()}
        values = _possible(wanted, project, staff)
        if newer:
            skipped.append(_left(task, _NEWER))
        elif values != wanted:
            skipped.append(_left(task, _PARTLY))
        if custom := values.pop("custom", None):
            values["custom"] = {UUID(k): v for k, v in custom.items()}
        if not values:
            continue
        result = await _change(tx, rights, task, values, staff)
        if isinstance(result, Skipped) and result.code == "dates_out_of_order":
            # Someone changed the other date. All but the dates can still go back
            skipped.append(result)
            values = {f: v for f, v in values.items() if f not in ("start_on", "due_on")}
            if not values:
                continue
            result = await _change(tx, rights, task, values, staff)
        if isinstance(result, Skipped):
            skipped.append(result)
        else:
            count += 1
            if "status_id" in values:
                again.append(steps[task.id])
    await tasks.finished(tx, _finished(again))
    return Outcome(id=None, tasks=count, skipped=skipped)


def _done(task: TaskDetail) -> str | None:
    return task.completed_at.isoformat() if task.completed_at else None


def _finished(steps: Sequence[Mapping[str, Any]]) -> dict[UUID, datetime]:
    """When tasks were completed, before the change that is undone."""
    return {UUID(s["task"]): datetime.fromisoformat(s["done"]) for s in steps if s.get("done")}


def _possible(
    values: Mapping[str, Any], project: projects.ProjectDetail, staff: Collection[UUID]
) -> dict[str, Any]:
    """Without what the project does not have any more: a status, a person, a label, a field."""
    out = dict(values)
    if "status_id" in out and out["status_id"] not in {s.id for s in project.statuses}:
        del out["status_id"]
    if out.get("owner_id") and out["owner_id"] not in staff:
        del out["owner_id"]
    if "contributor_ids" in out:
        out["contributor_ids"] = [c for c in out["contributor_ids"] if c in staff]
    if "label_ids" in out:
        out["label_ids"] = [i for i in out["label_ids"] if i in {x.id for x in project.labels}]
    if "custom" in out:
        out["custom"] = possible(project.fields, out["custom"], staff)
    return out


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
            # Not when somebody took it out since and put it back in: that was their decision
            await trash.restore(
                tx, rights, change.project_id, task_id, since=datetime.fromisoformat(step["at"])
            )
            count += 1
        except Problem:
            skipped.append(
                _left(task_id, ("gone", "This task has left the trash, or was deleted again"))
            )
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
                await tasks.fits_under(
                    tx, back.id, place.parent_id, None, height=_height(place.id, places)
                )
            except Problem:
                places[n] = place._replace(parent_id=None)
    there = await projects.get(tx, change.to_project_id)
    assert there is not None  # noqa: S101
    await moving.relocate(tx, going, there, back, places)
    await tasks.finished(tx, _finished([steps[t.id] for t in going]))
    await moving.gate_again(
        tx, back.id, {t.id: gate for t in going if (gate := steps[t.id].get("gate"))}
    )
    partly = await _link_again(tx, back.id, going, steps)
    partly |= await repeats.join_again(
        tx, back.id, {t.id: UUID(r) for t in going if (r := steps[t.id].get("repeat"))}
    )
    await trash.under_again(
        tx, back.id, {UUID(c): t for t in going for c in steps[t.id].get("behind", ())}
    )
    skipped += [_left(t, _PARTLY) for t in going if t.id in partly]
    return Outcome(id=None, tasks=len(going), skipped=skipped)


async def _link_again(
    tx: Tx, project_id: UUID, going: Sequence[TaskDetail], steps: Mapping[UUID, Mapping[str, Any]]
) -> set[UUID]:
    """What these waited for before they left. Not when others were made to wait meanwhile in a way
    that closes a circle. Then they come back without, and so does what they brought along, if
    being under their old parents is enough to close one. Returns those that lack something."""
    links = {
        t.id: [Dependency.model_validate(d) for d in steps[t.id].get("links", ())] for t in going
    }
    old = [d for some in links.values() for d in some]
    now = await dependencies.of_project(tx, project_id, trashed_too=True)
    try:
        await dependencies.refuse_circle(tx, project_id, [*now, *old])
    except Problem:
        lacking = {t.id for t in going if links[t.id]}
    else:
        await dependencies.give(tx, project_id, old)
        return set()
    try:
        await dependencies.refuse_circle(tx, project_id, now)
    except Problem:
        lacking |= await dependencies.drop_among(tx, project_id, [t.id for t in going])
    return lacking


def _back(
    task: TaskDetail, before: Mapping[str, Any], project: projects.ProjectDetail,
    staff: Collection[UUID],
) -> Placed:  # fmt: skip
    """What it had, as far as the project still has it."""
    old = {f: _typed(f, before[f]) for f in before}
    first = next(s for s in project.statuses if s.category in ("backlog", "ready", "active"))
    values = {f: v for f, v in old.items() if f not in ("parent_id", "number", "rank")}
    return Placed(
        task.id, old["parent_id"], old["number"], old["rank"],
        {"status_id": first.id, "owner_id": None} | _possible(values, project, staff),
    )  # fmt: skip


def _height(top: UUID, places: Sequence[Placed]) -> int:
    """How many levels these make from `top` down."""
    under = [_height(p.id, places) for p in places if p.parent_id == top]
    return 1 + max(under, default=0)


async def forget_old(engine: AsyncEngine) -> int:
    """A job: nothing can be undone after a day."""
    async with engine.begin() as conn:
        # The role it uses can reach only what is too old
        done = await conn.execute(text("DELETE FROM work.bulk_change"))
        return done.rowcount
