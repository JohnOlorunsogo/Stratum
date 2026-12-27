"""The plan of a project: when each task lies, what holds what back, and what moving one does to the
others. Links never move anything on their own. A person sees what would shift, and saves it all."""

import hashlib
import json
from collections.abc import Sequence
from datetime import date
from uuid import UUID

from pydantic import BaseModel

from core.kit.db import Tx
from core.kit.errors import Problem
from core.work import baselines, calendars, dependencies, repeats, schedule, tasks
from core.work.base import Day, hold, org_of
from core.work.baselines import Baseline
from core.work.dependencies import Dependency
from core.work.repeats import Repeat


class Dates(BaseModel):
    start_on: date | None
    due_on: date | None


class Shift(BaseModel):
    """Another place for a task."""

    task_id: UUID
    before: Dates
    after: Dates


class Move(BaseModel):
    """Where somebody wants a task. With `keep_days` only the start counts, and the task takes as
    many working days as it did."""

    task_id: UUID
    version: int
    start_on: Day | None
    due_on: Day | None
    keep_days: bool = False


class PlanPreview(BaseModel):
    """`token` says what was shown, so nothing else can be saved."""

    shifts: list[Shift]
    ends_on: date | None
    ends_on_before: date | None
    token: str


class WorkingDays(BaseModel):
    # Monday is 0
    weekdays: list[int]
    holidays: list[calendars.Holiday]


class ProjectPlan(BaseModel):
    dependencies: list[Dependency]
    # Working days a task can slip before the end of the project does. None left: it is critical
    slack: dict[UUID, int]
    # What lies earlier than the tasks it waits for allow, and where it would have to go
    too_early: list[Shift]
    ends_on: date | None
    # Working days a task takes its owner
    work_days: dict[UUID, int]
    working: WorkingDays
    baseline: Baseline | None
    # What comes again. A task names its own by `repeat_id`
    repeats: list[Repeat]


class _Loaded(BaseModel):
    model_config = {"arbitrary_types_allowed": True}

    items: list[schedule.Item]
    versions: dict[UUID, int]
    links: list[Dependency]
    calendar: schedule.Calendar
    away: dict[UUID, list[tuple[date, date]]]

    def plan(self, moves: dict[UUID, schedule.Dates] | None = None) -> schedule.Plan:
        try:
            return schedule.plan(
                self.items, [dependencies.link(d) for d in self.links], self.calendar,
                self.away, moves,
            )  # fmt: skip
        except schedule.TooFar as e:
            raise calendars.too_far() from e

    def shifts(self, plan: schedule.Plan) -> list[Shift]:
        return [
            Shift(
                task_id=i.id,
                before=Dates(start_on=i.start, due_on=i.due),
                after=Dates(start_on=plan.changed[i.id][0], due_on=plan.changed[i.id][1]),
            )
            for i in self.items
            if i.id in plan.changed
        ]


async def _load(tx: Tx, project_id: UUID) -> _Loaded:
    rows = await tx.all(
        "SELECT t.id, t.parent_id, t.start_on, t.due_on, t.work_days, t.milestone, t.owner_id,"
        " t.version, s.category FROM work.task t JOIN work.workflow_status s"
        "   ON s.org_id = t.org_id AND s.project_id = t.project_id AND s.id = t.status_id"
        " WHERE t.org_id = :org AND t.project_id = :p AND t.deleted_at IS NULL"
        " ORDER BY t.rank, t.id",
        org=org_of(tx), p=project_id,
    )  # fmt: skip
    states: dict[str, schedule.State] = {"done": "done", "cancelled": "cancelled"}
    return _Loaded(
        items=[
            schedule.Item(
                r.id, r.start_on, r.due_on, r.work_days, r.milestone,
                states.get(r.category, "open"), r.owner_id, r.parent_id,
            )
            for r in rows
        ],
        versions={r.id: r.version for r in rows},
        links=await dependencies.of_project(tx, project_id),
        calendar=calendars.engine(await calendars.of_project(tx, project_id)),
        away=await calendars.away(tx, {r.owner_id for r in rows if r.owner_id}),
    )  # fmt: skip


async def of_project(tx: Tx, project_id: UUID) -> ProjectPlan:
    now = await _load(tx, project_id)
    plan = now.plan()
    calendar = await calendars.of_project(tx, project_id)
    return ProjectPlan(
        dependencies=now.links, slack=plan.slack, too_early=now.shifts(plan), ends_on=_end(now),
        work_days={i.id: i.days for i in now.items if i.days is not None},
        working=WorkingDays(
            weekdays=sorted(now.calendar.weekdays), holidays=calendar.holidays if calendar else []
        ),
        baseline=await baselines.of_project(tx, project_id),
        repeats=await repeats.of_project(tx, project_id),
    )  # fmt: skip


def _keeps_days(item: schedule.Item, m: Move) -> bool:
    return bool(not item.milestone and m.start_on and m.keep_days and item.start and item.due)


def _wished(now: _Loaded, moves: Sequence[Move]) -> dict[UUID, schedule.Dates]:
    items = {i.id: i for i in now.items}
    out: dict[UUID, schedule.Dates] = {}
    for m in moves:
        item = items.get(m.task_id)
        if item is None:
            raise Problem(422, "unknown_task", "The project has no such task")
        if now.versions[m.task_id] != m.version:
            raise Problem(409, "task_changed", "Someone else changed one of these tasks first")
        if item.milestone:
            if m.start_on:
                raise Problem(422, "milestone_has_start", "A milestone has a single date")
        elif _keeps_days(item, m) and m.start_on and item.start and item.due:
            away = now.away.get(item.owner, ()) if item.owner else ()
            try:
                days = item.days or schedule.working_days(
                    item.start, item.due, now.calendar, away
                )  # fmt: skip
                out[m.task_id] = schedule.span(m.start_on, max(1, days), now.calendar, away)
            except schedule.TooFar as e:
                raise calendars.too_far() from e
            continue
        if m.start_on and m.due_on and m.due_on < m.start_on:
            raise Problem(422, "dates_out_of_order", "The due date is before the start date")
        out[m.task_id] = (m.start_on, m.due_on)
    return out


def _preview(now: _Loaded, moves: Sequence[Move]) -> PlanPreview:
    plan = now.plan(_wished(now, moves))
    shifts = now.shifts(plan)
    said = json.dumps([s.model_dump(mode="json") for s in shifts])
    return PlanPreview(
        shifts=shifts, ends_on=plan.ends_on, ends_on_before=_end(now),
        token=hashlib.sha256(said.encode()).hexdigest()[:32],
    )  # fmt: skip


def _end(now: _Loaded) -> date | None:
    """As it is, before anything is moved."""
    return max(
        (d for i in now.items if i.state == "open" for d in (i.due or i.start,) if d), default=None
    )


async def preview(tx: Tx, project_id: UUID, moves: Sequence[Move]) -> PlanPreview:
    return _preview(await _load(tx, project_id), moves)


async def save(
    tx: Tx, project_id: UUID, moves: Sequence[Move], token: str
) -> list[tasks.Redated]:  # fmt: skip
    """All that was shown, or nothing. Returns what each task had before."""
    # Waits for every other change in the project, so nothing can slip in between
    await hold(tx, project_id, "UPDATE")
    now = await _load(tx, project_id)
    found = _preview(now, moves)
    if found.token != token:
        raise Problem(
            409, "changed_since_preview", "Something changed since you looked", current=found
        )
    items = {i.id: i for i in now.items}
    # Only what a person placed is measured again. What was pushed takes as long as before
    placed = {
        m.task_id for m in moves if not (_keeps_days(items[m.task_id], m) and items[m.task_id].days)
    }
    again = [s for s in found.shifts if s.task_id in placed]
    measured = await calendars.work_days(
        tx, project_id,
        [(s.after.start_on, s.after.due_on, items[s.task_id].owner) for s in again],
    )  # fmt: skip
    days = {i.id: i.days for i in now.items} | dict(
        zip((s.task_id for s in again), measured, strict=True)
    )
    return await tasks.redate(
        tx, project_id,
        [
            tasks.Redated(
                s.task_id, s.after.start_on, s.after.due_on,
                None if items[s.task_id].milestone else days[s.task_id],
            )
            for s in found.shifts
        ],
    )  # fmt: skip
