"""Time entries, the timer and timesheets."""

from collections.abc import Sequence
from datetime import date, datetime
from typing import Annotated, Any, Self
from uuid import UUID

from fastapi import APIRouter, Response
from pydantic import BaseModel, Field, model_validator

from core.identity.public import InOrg, OrgContext, roles_of
from core.kit.api import Body, Limit, Page, conflict, decode_cursor, encode_cursor, etag
from core.kit.errors import Problem, not_found
from core.kit.runtime import Run, Runtime
from core.time_budget import entries, rates, sheets, timer
from core.time_budget.base import (
    Monday,
    Note,
    Repeatable,
    Stale,
    Version,
    Worked,
    a_project,
    books,
    not_archived,
    open_project,
    require,
)
from core.time_budget.entries import DAY, MINUTE, Entry
from core.time_budget.names import ProjectName, TaskName, look_up
from core.time_budget.sheets import Sheet
from core.time_budget.timer import Timer
from core.work.public import approvers, task_facts

router = APIRouter()

Length = Annotated[int, Field(ge=MINUTE, le=DAY)]


class NewTime(Body):
    project_id: UUID
    task_id: UUID | None = None
    worked_on: Worked
    seconds: Length
    billable: bool = True
    note: Note | None = None


class TimeChange(Body):
    """Send only the fields to change. A new project takes the task away unless one is sent."""

    project_id: UUID | None = None
    task_id: UUID | None = None
    worked_on: Worked | None = None
    seconds: Length | None = None
    billable: bool | None = None
    note: Note | None = None

    @model_validator(mode="after")
    def _required_stay_set(self) -> Self:
        for f in ("project_id", "worked_on", "seconds", "billable"):
            if f in self.model_fields_set and getattr(self, f) is None:
                raise ValueError(f"{f} cannot be empty")
        return self


class Correction(Body):
    """What approved time should have been. Zero seconds takes it away."""

    seconds: int = Field(ge=0, le=DAY)
    billable: bool
    note: Note


class Corrected(BaseModel):
    entries: list[Entry]


class NewTimer(Body):
    project_id: UUID
    task_id: UUID | None = None
    billable: bool = True
    note: Note | None = None
    today: Worked = Field(description="The day it is where the person is")
    seconds: Length | None = Field(
        default=None, description="How long the timer that now stops really ran"
    )


class TimerChange(Body):
    billable: bool | None = None
    note: Note | None = None


class Stopping(Body):
    seconds: Length | None = Field(
        default=None, description="How long it really was. Needed after more than 10 hours"
    )


class Returning(Body):
    reason: Note


class EntryView(Entry):
    person: str
    # Null when the reader can no longer see it
    project: ProjectName | None
    task: TaskName | None


class Stopped(BaseModel):
    seconds: int
    # Null when it ran in another organization
    entry: Entry | None


class TimerView(BaseModel):
    org_id: UUID
    started_at: datetime
    started_on: date
    version: int
    # All of these are null for a timer that runs in another organization
    project_id: UUID | None = None
    task_id: UUID | None = None
    billable: bool | None = None
    note: str | None = None
    project: ProjectName | None = None
    task: TaskName | None = None


class TimerState(BaseModel):
    timer: TimerView | None


class SheetView(Sheet):
    person: str
    project: ProjectName | None
    may_decide: bool


class SheetDetail(SheetView):
    entries: list[EntryView]


class Week(BaseModel):
    week_on: date
    entries: list[EntryView]
    timesheets: list[SheetView]


async def _entry_views(run: Runtime, org: OrgContext, found: Sequence[Entry]) -> list[EntryView]:
    n = await look_up(
        run, org, {e.project_id for e in found}, {e.task_id for e in found},
        {e.user_id for e in found},
    )  # fmt: skip
    return [
        EntryView(
            **e.model_dump(), person=n.people.get(e.user_id, ""),
            project=n.project(e.project_id), task=n.task(e.task_id),
        )
        for e in found
    ]  # fmt: skip


async def _timer_state(run: Runtime, org: OrgContext, found: Timer | None) -> TimerState:
    if found is None:
        return TimerState(timer=None)
    seen = found.model_dump(include=set(Timer.model_fields))
    if found.org_id != org.org_id:
        # That one runs is all this organization may tell. The other can ask for more to sign in
        kept = ("org_id", "started_at", "started_on", "version")
        return TimerState(timer=TimerView(**{f: seen[f] for f in kept}))
    n = await look_up(run, org, [found.project_id], [found.task_id])
    return TimerState(
        timer=TimerView(**seen, project=n.project(found.project_id), task=n.task(found.task_id))
    )


async def _may_decide(run: Runtime, org: OrgContext, found: Sequence[Sheet]) -> set[UUID]:
    """Those of the timesheets this person may approve. Never their own, unless there is nobody
    else in the organization who approves anything."""
    roles = await run.authz.which(
        org.user_id, "can_approve_time", sorted({f"project:{s.project_id}" for s in found})
    )
    mine = [s for s in found if s.user_id == org.user_id]
    alone = bool(mine) and await approvers(run, org.org_id) <= {org.user_id}
    return {
        s.id
        for s in found
        if f"project:{s.project_id}" in roles and (s.user_id != org.user_id or alone)
    }


async def _sheet_views(run: Runtime, org: OrgContext, found: Sequence[Sheet]) -> list[SheetView]:
    if not found:
        return []
    n = await look_up(run, org, {s.project_id for s in found}, people={s.user_id for s in found})
    may = await _may_decide(run, org, [s for s in found if s.state == "submitted"])
    return [
        SheetView(
            **s.model_dump(), person=n.people.get(s.user_id, ""), project=n.project(s.project_id),
            may_decide=s.id in may,
        )
        for s in found
    ]  # fmt: skip


async def _week(run: Runtime, org: OrgContext, week_on: date) -> Week:
    async with books(run, org) as tx:
        found = await entries.find(
            tx, user_id=org.user_id, first=week_on, last=date.fromordinal(week_on.toordinal() + 6)
        )
        sent = await sheets.of_week(tx, org.user_id, week_on)
    return Week(
        week_on=week_on,
        entries=await _entry_views(run, org, found),
        timesheets=await _sheet_views(run, org, sent),
    )


async def _may_log(run: Runtime, org: OrgContext, project_id: UUID, task_id: UUID | None) -> None:
    await require(run, org, "can_log_time", project_id)
    await open_project(run, org.org_id, project_id)
    if task_id is not None:
        task = (await task_facts(run, org.org_id, [task_id])).get(task_id)
        if task is None or task.project_id != project_id:
            raise Problem(422, "unknown_task", "This project has no such task")


async def _own(run: Runtime, org: OrgContext, entry_id: UUID) -> Entry:
    """Someone else's answers as if it were not there, except to who may approve it."""
    async with books(run, org) as tx:
        entry = await entries.get(tx, entry_id)
    if entry.user_id != org.user_id:
        await run.authz.require_read(org.user_id, "can_approve_time", f"project:{entry.project_id}")
        raise Problem(403, "not_yours", "Only the person who worked this time can change it")
    return entry


async def _approves(run: Runtime, org: OrgContext, project_id: UUID) -> None:
    """Others learn nothing of someone's time, not even that it is there."""
    await run.authz.require_change(
        org.user_id, "can_approve_time", f"project:{project_id}", visible="can_approve_time"
    )


# --- time entries -----------------------------------------------------------


@router.get("/time-entries", operation_id="listTime")
async def list_time(
    org: InOrg, run: Run, project_id: UUID | None = None, task_id: UUID | None = None,
    first: date | None = None, last: date | None = None,
    limit: Limit = 50, cursor: str | None = None,
) -> Page[EntryView]:  # fmt: skip
    """Everyone's time on a project or task, for its leads and managers. On a task, others see
    their own. Without either, the caller's own."""
    who: UUID | None = org.user_id
    if task_id is not None:
        task = (await task_facts(run, org.org_id, [task_id])).get(task_id)
        if task is None or project_id not in (None, task.project_id):
            raise not_found()
        project_id = task.project_id
        await run.authz.require_read(org.user_id, "can_view_internal", f"project:{project_id}")
        if await run.authz.allowed(
            org.user_id, "can_approve_time", f"project:{project_id}", change=False
        ):
            who = None
    elif project_id is not None:
        await require(run, org, "can_approve_time", project_id)
        who = None
    after = decode_cursor(cursor, (date.fromisoformat, UUID)) if cursor else None
    async with books(run, org) as tx:
        found = await entries.find(
            tx, user_id=who, project_id=project_id, task_id=task_id, first=first, last=last,
            after=(after[0], after[1]) if after else None, limit=limit + 1,
        )  # fmt: skip
    page = found[:limit]
    more = len(found) > limit
    return Page(
        items=await _entry_views(run, org, page),
        next_cursor=encode_cursor(page[-1].worked_on, page[-1].id) if more else None,
    )


@router.post("/time-entries", status_code=201, operation_id="logTime")
async def log_time(body: NewTime, org: InOrg, run: Run, repeat: Repeatable) -> Entry:
    await _may_log(run, org, body.project_id, body.task_id)
    async with books(run, org) as tx:
        return await repeat.run(
            tx, body, Entry, lambda: entries.add(tx, user_id=org.user_id, **body.model_dump())
        )


@router.patch("/time-entries/{entry_id}", operation_id="changeTime")
async def change_time(
    entry_id: UUID, body: TimeChange, org: InOrg, run: Run, version: Version, response: Response
) -> Entry:
    now = await _own(run, org, entry_id)
    values: dict[str, Any] = body.model_dump(exclude_unset=True)
    project_id = values.get("project_id", now.project_id)
    if project_id != now.project_id:
        values.setdefault("task_id", None)
    # The task it has may be gone from the project since. Only a new pair has to fit
    task_id = values.get("task_id", now.task_id)
    same = (project_id, task_id) == (now.project_id, now.task_id)
    await _may_log(run, org, project_id, None if same else task_id)
    try:
        async with books(run, org) as tx:
            entry = await entries.change(tx, entry_id, version, values)
    except Stale as e:
        raise conflict(e.current, e.version) from e
    response.headers["ETag"] = etag(entry.version)
    return entry


@router.delete("/time-entries/{entry_id}", status_code=204, operation_id="removeTime")
async def remove_time(entry_id: UUID, org: InOrg, run: Run) -> None:
    async with books(run, org) as tx:
        entry = await entries.get(tx, entry_id)
    if entry.user_id == org.user_id or entry.created_by != org.user_id:
        await _own(run, org, entry_id)
        if entry.created_by != org.user_id:
            raise Problem(403, "not_yours", "An approver made this correction")
    else:
        # Their own correction of someone else's time, which was returned
        await _approves(run, org, entry.project_id)
    await not_archived(run, org.org_id, entry.project_id)
    async with books(run, org) as tx:
        await entries.remove(tx, entry_id)


@router.post("/time-entries/{entry_id}/correct", status_code=201, operation_id="correctTime")
async def correct_time(
    entry_id: UUID, body: Correction, org: InOrg, run: Run, repeat: Repeatable
) -> Corrected:
    async with books(run, org) as tx:
        entry = await entries.get(tx, entry_id)
    mine = entry.user_id == org.user_id
    if mine:
        await require(run, org, "can_log_time", entry.project_id)
    else:
        await _approves(run, org, entry.project_id)
    await open_project(run, org.org_id, entry.project_id)

    async def put_right() -> Corrected:
        made = await entries.correct(
            tx, entry_id, seconds=body.seconds, billable=body.billable, note=body.note
        )
        if not mine:
            # They may have left, or never look again. It still needs an approval of its own
            week = date.fromordinal(entry.worked_on.toordinal() - entry.worked_on.weekday())
            await sheets.submit(tx, entry.user_id, week, only=[e.id for e in made])
            made = [await entries.get(tx, e.id) for e in made]
        return Corrected(entries=made)

    async with books(run, org) as tx:
        return await repeat.run(tx, body, Corrected, put_right)


# --- the timer --------------------------------------------------------------


@router.get("/timer", operation_id="getTimer")
async def get_timer(org: InOrg, run: Run) -> TimerState:
    async with books(run, org) as tx:
        found = await timer.running(tx, org.user_id)
    return await _timer_state(run, org, found)


@router.post("/timer", status_code=201, operation_id="startTimer")
async def start_timer(body: NewTimer, org: InOrg, run: Run, repeat: Repeatable) -> TimerState:
    """Stops and saves the one that runs, in whichever organization it does."""
    await _may_log(run, org, body.project_id, body.task_id)
    async with books(run, org) as tx:
        found = await repeat.run(
            tx, body, Timer, lambda: timer.start(tx, org.user_id, **body.model_dump())
        )
    return await _timer_state(run, org, found)


@router.patch("/timer", operation_id="changeTimer")
async def change_timer(body: TimerChange, org: InOrg, run: Run, version: Version) -> TimerState:
    values = body.model_dump(exclude_unset=True)
    if values.get("billable", True) is None:
        raise Problem(422, "invalid_request", "billable cannot be empty")
    try:
        async with books(run, org) as tx:
            found = await timer.change(tx, org.user_id, version, values)
    except Stale as e:
        raise conflict(e.current, e.version) from e
    return await _timer_state(run, org, found)


@router.post("/timer/stop", operation_id="stopTimer")
async def stop_timer(body: Stopping, org: InOrg, run: Run, repeat: Repeatable) -> Stopped:
    async def stop() -> Stopped:
        entry = await timer.stop(tx, org.user_id, seconds=body.seconds)
        there = await tx.value(
            "SELECT EXISTS (SELECT FROM time_budget.time_entry WHERE org_id = :org AND id = :id)",
            org=org.org_id, id=entry.id,
        )  # fmt: skip
        return Stopped(seconds=entry.seconds, entry=entry if there else None)

    async with books(run, org) as tx:
        return await repeat.run(tx, body, Stopped, stop)


@router.delete("/timer", status_code=204, operation_id="discardTimer")
async def discard_timer(org: InOrg, run: Run) -> None:
    async with books(run, org) as tx:
        await timer.discard(tx, org.user_id)


# --- weeks and timesheets ---------------------------------------------------


@router.get("/weeks/{week_on}", operation_id="getWeek")
async def get_week(week_on: Monday, org: InOrg, run: Run) -> Week:
    """The caller's own."""
    return await _week(run, org, week_on)


@router.post("/weeks/{week_on}/submit", operation_id="submitWeek")
async def submit_week(week_on: Monday, org: InOrg, run: Run) -> Week:
    async with books(run, org) as tx:
        if not await sheets.submit(tx, org.user_id, week_on):
            raise Problem(409, "nothing_to_submit", "There is no unsubmitted time in this week")
    return await _week(run, org, week_on)


@router.post("/weeks/{week_on}/withdraw", operation_id="withdrawWeek")
async def withdraw_week(week_on: Monday, org: InOrg, run: Run) -> Week:
    async with books(run, org) as tx:
        await sheets.withdraw(tx, org.user_id, week_on)
    return await _week(run, org, week_on)


@router.get("/timesheets", operation_id="listTimesheets")
async def list_timesheets(
    org: InOrg, run: Run, limit: Limit = 50, cursor: str | None = None
) -> Page[SheetView]:
    """Those that wait, on projects the caller approves for."""
    async with books(run, org) as tx:
        projects = await sheets.waiting_projects(tx)
    seen = await run.authz.which(
        org.user_id, "can_approve_time", [f"project:{p}" for p in projects]
    )
    after = decode_cursor(cursor, (date.fromisoformat, UUID)) if cursor else None
    async with books(run, org) as tx:
        found = await sheets.waiting(
            tx, [p for p in projects if f"project:{p}" in seen],
            after=(after[0], after[1]) if after else None, limit=limit + 1,
        )  # fmt: skip
    page = found[:limit]
    more = len(found) > limit
    return Page(
        items=await _sheet_views(run, org, page),
        next_cursor=encode_cursor(page[-1].week_on, page[-1].id) if more else None,
    )


async def _readable_sheet(run: Runtime, org: OrgContext, sheet_id: UUID) -> Sheet:
    async with books(run, org) as tx:
        sheet = await sheets.get(tx, sheet_id)
    if sheet.user_id != org.user_id:
        await run.authz.require_read(org.user_id, "can_approve_time", f"project:{sheet.project_id}")
    return sheet


@router.get("/timesheets/{sheet_id}", operation_id="getTimesheet")
async def get_timesheet(sheet_id: UUID, org: InOrg, run: Run, response: Response) -> SheetDetail:
    await _readable_sheet(run, org, sheet_id)
    async with books(run, org) as tx:
        # Together, so the version stands for exactly these entries
        sheet = await sheets.get(tx, sheet_id)
        found = await entries.find(tx, timesheet_id=sheet_id)
    response.headers["ETag"] = etag(sheet.version)
    [view] = await _sheet_views(run, org, [sheet])
    return SheetDetail(**view.model_dump(), entries=await _entry_views(run, org, found))


async def _decide(
    run: Runtime, org: OrgContext, sheet_id: UUID, version: int, *, approve: bool,
    reason: str | None = None,
) -> SheetView:  # fmt: skip
    sheet = await _readable_sheet(run, org, sheet_id)
    await require(run, org, "can_approve_time", sheet.project_id)
    if sheet.user_id == org.user_id and not await _may_decide(run, org, [sheet]):
        raise Problem(403, "own_timesheet", "Someone else has to approve your own time")
    if not approve and not await roles_of(run, org.org_id, [sheet.user_id]):
        # Returned, it would be on nobody's list
        raise Problem(409, "person_left", "This person has left. Approve the time, then correct it")
    project = await a_project(run, org.org_id, sheet.project_id)
    try:
        async with books(run, org) as tx:
            terms = await rates.settle(tx, project)
            sheet = await sheets.decide(
                tx, sheet_id, version, terms, approve=approve, reason=reason
            )
    except Stale as e:
        raise conflict(e.current, e.version) from e
    [view] = await _sheet_views(run, org, [sheet])
    return view


@router.post("/timesheets/{sheet_id}/approve", operation_id="approveTimesheet")
async def approve_timesheet(sheet_id: UUID, org: InOrg, run: Run, version: Version) -> SheetView:
    return await _decide(run, org, sheet_id, version, approve=True)


@router.post("/timesheets/{sheet_id}/return", operation_id="returnTimesheet")
async def return_timesheet(
    sheet_id: UUID, body: Returning, org: InOrg, run: Run, version: Version
) -> SheetView:
    return await _decide(run, org, sheet_id, version, approve=False, reason=body.reason)
