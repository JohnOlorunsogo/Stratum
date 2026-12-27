"""Tasks that come again. Each is an ordinary task, made the day before it begins as a copy of the
newest one, so a better description or another owner carries on by itself."""

from calendar import monthrange
from collections.abc import Collection, Mapping
from datetime import UTC, date, datetime, timedelta
from typing import Any, Literal
from uuid import UUID, uuid7

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from core.identity.public import standing_of
from core.kit.db import Module, Tx
from core.kit.errors import Problem, not_found
from core.kit.logs import log
from core.kit.runtime import Runtime
from core.work import (
    calendars,
    dependencies,
    history,
    members,
    moving,
    schedule,
    tasks,
    tell,
    workflow,
)  # fmt: skip
from core.work.base import columns, hold, org_of, read
from core.work.happenings import TASK_CHANGED
from core.work.history import Changed
from core.work.tasks import Ready, TaskDetail

type Unit = Literal["day", "week", "month"]


class Rule(BaseModel):
    """Days are working days. When a day of the month is none, the next working day of that month
    is taken, or else the last one."""

    unit: Unit
    every: int
    # For weeks only. Monday is 0
    weekdays: list[int]
    until: date | None


class Repeat(Rule):
    id: UUID
    next_on: date | None


_RULE = "unit, every, weekdays, until"
# In days. Every one that was missed since is walked past, so there must be an end to them
OLDEST = 5 * 366


# --- when -------------------------------------------------------------------


def following(rule: Rule, starts_on: date, after: date, calendar: schedule.Calendar) -> date | None:
    """The first day after this one that the rule asks for. None once it has ended."""
    match rule.unit:
        case "day":
            found = schedule.Ruler(calendar, after + timedelta(days=1)).day(rule.every - 1)
        case "week":
            found = _week(rule, starts_on, after)
        case "month":
            found = _month(rule.every, starts_on, after)
    if rule.until and placed(rule, found, calendar) > rule.until:
        return None
    return found


def _week(rule: Rule, starts_on: date, after: date) -> date:
    first = starts_on - timedelta(days=starts_on.weekday())
    day = after + timedelta(days=1)
    while day.weekday() not in rule.weekdays or (day - first).days // 7 % rule.every:
        day += timedelta(days=1)
    return day


def _month(every: int, starts_on: date, after: date) -> date:
    n = max(0, (after.year - starts_on.year) * 12 + after.month - starts_on.month)
    n -= n % every
    while True:
        year, month = divmod(starts_on.year * 12 + starts_on.month - 1 + n, 12)
        # The 31st is the last day in shorter months
        day = date(year, month + 1, min(starts_on.day, monthrange(year, month + 1)[1]))
        if day > after:
            return day
        n += every


def placed(rule: Rule, on: date, calendar: schedule.Calendar) -> date:
    """Where the task goes. A weekday somebody chose is meant, even if it is a day off."""
    if rule.unit == "week":
        return on
    ruler = schedule.Ruler(calendar, on)
    later = ruler.day(0)
    return later if later.month == on.month else ruler.day(-1)


# --- changing it ------------------------------------------------------------


async def of_project(tx: Tx, project_id: UUID) -> list[Repeat]:
    rows = await tx.all(
        f"SELECT id, {_RULE}, next_on FROM work.repeat"  # noqa: S608
        " WHERE org_id = :org AND project_id = :p ORDER BY id",
        org=org_of(tx), p=project_id,
    )  # fmt: skip
    return [read(Repeat, r) for r in rows]


class _Kept(Repeat):
    starts_on: date
    last_on: date
    created_by: UUID


async def _of(tx: Tx, repeat_id: UUID | None) -> _Kept | None:
    row = repeat_id and await tx.one(
        f"SELECT {columns(_Kept)} FROM work.repeat"  # noqa: S608
        " WHERE org_id = :org AND id = :id FOR UPDATE",
        org=org_of(tx), id=repeat_id,
    )  # fmt: skip
    return read(_Kept, row) if row else None


async def _newest(tx: Tx, repeat_id: UUID) -> UUID | None:
    found: UUID | None = await tx.value(
        "SELECT id FROM work.task WHERE org_id = :org AND repeat_id = :id AND deleted_at IS NULL"
        " ORDER BY number DESC LIMIT 1",
        org=org_of(tx), id=repeat_id,
    )  # fmt: skip
    return found


def _today() -> date:
    return datetime.now(UTC).date()


async def put(tx: Tx, project_id: UUID, task_id: UUID, rule: Rule) -> Repeat:
    """Starts a series with this task, or changes the rule of the one it is in."""
    await hold(tx, project_id)
    task = await _here(tx, project_id, task_id)
    old = await _of(tx, task.repeat_id)
    newest = task
    if old:
        last = await _newest(tx, old.id)
        newest = await _here(tx, project_id, last) if last else task
    first = last_on = newest.start_on or newest.due_on
    if first is None or last_on is None:
        raise Problem(422, "no_date", "Give the task a date first. It repeats from there")
    if old and old.unit == rule.unit:
        # The first of the month stays the first, though the newest one gave way to a Sunday
        first, last_on = old.starts_on, old.last_on
    if last_on < _today() - timedelta(days=OLDEST):
        raise Problem(
            422,
            "date_too_old",
            "Give the task a date of the last five years. It repeats from there",
        )
    # Refuses a tree that the job could never copy
    await moving.trees(tx, project_id, [newest.id])
    calendar = calendars.engine(await calendars.of_project(tx, project_id))
    try:
        next_on = following(rule, first, last_on, calendar)
        # Not those of the past: nobody wants a year of forgotten weeks at once
        while next_on and next_on < _today():
            next_on = following(rule, first, next_on, calendar)
    except (schedule.TooFar, OverflowError, ValueError) as e:
        raise calendars.too_far() from e
    repeat_id = old.id if old else uuid7()
    await tx.run(
        "INSERT INTO work.repeat (org_id, id, project_id, unit, every, weekdays, until, starts_on,"
        " last_on, next_on, created_by) VALUES (:org, :id, :p, :unit, :every,"
        " CAST(:weekdays AS smallint[]), :until, :first, :last, :next, :by)"
        " ON CONFLICT (org_id, id) DO UPDATE SET unit = excluded.unit, every = excluded.every,"
        " weekdays = excluded.weekdays, until = excluded.until, starts_on = excluded.starts_on,"
        " last_on = excluded.last_on, next_on = excluded.next_on",
        **rule.model_dump(include={"unit", "every", "weekdays", "until"}),
        org=org_of(tx), id=repeat_id, p=project_id, first=first, last=last_on,
        next=next_on, by=tx.user_id,
    )  # fmt: skip
    if not old:
        await tx.run(
            "UPDATE work.task SET repeat_id = :id, version = version + 1"
            " WHERE org_id = :org AND id = :task",
            org=org_of(tx), id=repeat_id, task=task_id,
        )  # fmt: skip
        await tell.tasks(
            tx, TASK_CHANGED, project_id, [(task_id, task.version + 1)], changed=["repeat_id"]
        )
    new = Repeat(**rule.model_dump(include=set(Rule.model_fields)), id=repeat_id, next_on=next_on)
    if _said(old) != _said(new):
        await _noted(tx, project_id, task_id, old, new)
    return new


async def stop(tx: Tx, project_id: UUID, task_id: UUID) -> None:
    """The tasks it made stay. They still name the series on screens that have not looked again,
    but the plan no longer knows it, and that is what counts."""
    await hold(tx, project_id)
    task = await _here(tx, project_id, task_id)
    old = await _of(tx, task.repeat_id)
    if old is None:
        raise not_found()
    await tx.run(
        "DELETE FROM work.repeat WHERE org_id = :org AND id = :id", org=org_of(tx), id=old.id
    )
    await _noted(tx, project_id, task_id, old, None)


async def join_again(tx: Tx, project_id: UUID, series: Mapping[UUID, UUID]) -> set[UUID]:
    """Tasks that are back in the project, each with the series it was in. Returns those whose
    series has ended meanwhile."""
    for task_id, repeat_id in series.items():
        await tx.run(
            "UPDATE work.task SET repeat_id = :id WHERE org_id = :org AND id = :task"
            " AND EXISTS (SELECT FROM work.repeat r"
            "   WHERE r.org_id = :org AND r.project_id = :p AND r.id = :id)",
            org=org_of(tx), id=repeat_id, task=task_id, p=project_id,
        )  # fmt: skip
    rows = await tx.all(
        "SELECT id FROM work.task WHERE org_id = :org AND id = ANY(:ids) AND repeat_id IS NULL",
        org=org_of(tx), ids=list(series),
    )  # fmt: skip
    return {r.id for r in rows}


async def _here(tx: Tx, project_id: UUID, task_id: UUID) -> TaskDetail:
    task = await tasks.get(tx, task_id)
    if task is None or task.project_id != project_id:
        raise not_found()
    return task


def _said(rule: Rule | None) -> dict[str, Any] | None:
    return None if rule is None else rule.model_dump(mode="json", include=set(Rule.model_fields))


async def _noted(
    tx: Tx, project_id: UUID, task_id: UUID, old: Rule | None, new: Rule | None
) -> None:
    await history.note(tx, project_id, task_id, [Changed("repeats", _said(old), _said(new))])
    await dependencies.told(tx, project_id, "repeats")


# --- making the next one ----------------------------------------------------


async def make_due(engine: AsyncEngine, run: Runtime) -> int:
    """A job, every hour. Returns how many tasks it made."""
    made, after = 0, UUID(int=0)
    while True:
        async with engine.connect() as conn:
            rows = (
                await conn.execute(
                    text(
                        "SELECT org_id, id, project_id FROM work.repeat"
                        " WHERE next_on <= CASE WHEN unit = 'month' THEN CAST(:month AS date)"
                        "   ELSE CAST(:day AS date) END AND id > :after ORDER BY id LIMIT 500"
                    ),
                    {
                        "day": _today() + timedelta(days=1),
                        # One that gives way to an earlier day does so within its month
                        "month": _today() + timedelta(days=31),
                        "after": after,
                    },
                )
            ).all()
        if not rows:
            return made
        for r in rows:
            try:
                made += await _make_next(run, r.org_id, r.project_id, r.id)
            except Exception:
                # One that fails must not hold up all the others
                log.exception("a repeating task failed", extra={"repeat": str(r.id)})
        after = rows[-1].id


async def _make_next(run: Runtime, org_id: UUID, project_id: UUID, repeat_id: UUID) -> bool:
    if (await standing_of(run, org_id)).over:
        return False  # The next one is made when there is a plan again
    staff = await members.staff_of(run, org_id, project_id)
    async with run.db.transaction(Module.WORK, org_id=org_id) as tx:
        project = await tx.one(
            "SELECT archived_at IS NULL AND deleted_at IS NULL"
            " AND status IN ('planned', 'active') AS going"
            " FROM work.project WHERE org_id = :org AND id = :p FOR NO KEY UPDATE",
            org=org_id, p=project_id,
        )  # fmt: skip
        # On hold, finished or archived: nothing until it goes on, and then only the last one
        if project is None or not project.going:
            return False
        rule = await _of(tx, repeat_id)
        soon = _today() + timedelta(days=1)
        if rule is None or rule.next_on is None:
            return False
        calendar = calendars.engine(await calendars.of_project(tx, project_id))
        if placed(rule, rule.next_on, calendar) > soon:
            return False
        newest = await _newest(tx, repeat_id)
        if newest is None:
            # All of them were deleted, or went to another project
            await tx.run(
                "DELETE FROM work.repeat r WHERE org_id = :org AND id = :id AND NOT EXISTS ("
                "  SELECT FROM work.task t WHERE t.org_id = r.org_id AND t.repeat_id = r.id)",
                org=org_id, id=repeat_id,
            )  # fmt: skip
            return False
        on = rule.next_on
        while (then := following(rule, rule.starts_on, on, calendar)) and (
            placed(rule, then, calendar) <= soon
        ):
            on = then
        await _copy(tx, project_id, newest, repeat_id, placed(rule, on, calendar), calendar,
                    set(staff), rule.created_by, weekly=rule.unit == "week")  # fmt: skip
        await tx.run(
            "UPDATE work.repeat SET last_on = :last, next_on = :next"
            " WHERE org_id = :org AND id = :id",
            org=org_id, id=repeat_id, last=on, next=then,
        )  # fmt: skip
        await dependencies.told(tx, project_id, "repeats")
        return True


async def _copy(
    tx: Tx, project_id: UUID, newest: UUID, repeat_id: UUID, on: date,
    calendar: schedule.Calendar, staff: Collection[UUID], created_by: UUID, *, weekly: bool,
) -> None:  # fmt: skip
    """With its subtasks, which keep their distance in working days."""
    found = await moving.trees(tx, project_id, [newest])
    first = found[0]
    # Without any dates left, the new one is due on the day
    before, after = (
        schedule.Ruler(calendar, first.start_on or first.due_on or on), schedule.Ruler(calendar, on)
    )  # fmt: skip

    def day(d: date | None, *, last: bool) -> date | None:
        if d is None:
            return None
        return after.day(before.last(d) if last else before.first(d))

    statuses = await workflow.of_project(tx, project_id)
    fresh = next(s for s in statuses if s.category in workflow.OPEN)
    above = await tasks.get(tx, first.parent_id) if first.parent_id else None
    closed = {s.id for s in statuses if s.category not in workflow.OPEN}
    under = above.id if above and above.status_id not in closed else None
    copies = {t.id: uuid7() for t in found}
    ready = []
    for t in found:
        root = t is first
        start, due = day(t.start_on, last=False), day(t.due_on, last=True)
        if root:
            if (
                weekly
                and t.start_on
                and t.due_on
                and not (calendar.works(t.start_on) and calendar.works(t.due_on))
            ):
                # Work on a weekend is meant to be there, and has no length in working days
                due = on + (t.due_on - t.start_on)
            start, due = (on, max(due or on, on)) if t.start_on else (None, on)
            due = due if t.due_on or not t.start_on else None
        elif start and due:
            due = max(start, due)
        ready.append(
            Ready(
                id=copies[t.id], parent_id=under if root else copies[t.parent_id or first.id],
                title=t.title, description=t.description, status=fresh, priority=t.priority,
                owner_id=t.owner_id if t.owner_id in staff else None,
                contributor_ids=[c for c in t.contributor_ids if c in staff],
                label_ids=t.label_ids, start_on=start, due_on=due, milestone=t.milestone,
                estimate_secs=t.estimate_secs, role=t.role, custom=t.custom,
                repeat_id=repeat_id if root else None,
            )
        )  # fmt: skip
    await tasks.create_many(tx, project_id, ready, created_by=created_by)
