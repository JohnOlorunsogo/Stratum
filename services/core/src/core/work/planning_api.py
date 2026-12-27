"""Dependencies, the schedule, baselines, working calendars and time off."""

from datetime import date
from typing import Annotated, Self
from uuid import UUID

from fastapi import APIRouter, Query
from pydantic import Field, model_validator

from core.identity.public import InOrg, OrgContext, roles_of
from core.kit.api import Body, conflict
from core.kit.errors import Problem, not_found
from core.kit.runtime import Run, Runtime
from core.work import baselines, bulk, calendars, dependencies, plan, repeats
from core.work.base import MANY_AT_ONCE, Repeatable, Stale, Version, hold, work
from core.work.bulk import Outcome
from core.work.calendars import Holiday, HolidayCountry, TimeOff, WorkingCalendar
from core.work.dependencies import Dependency
from core.work.members_api import administrator
from core.work.plan import Move, PlanPreview, ProjectPlan
from core.work.repeats import Repeat, Rule, Unit
from core.work.schedule import Kind
from core.work.tasks_api import readable

router = APIRouter()


async def _planner(run: Runtime, org: OrgContext, project_id: UUID) -> None:
    """Leads and managers. Dates and who waits for whom are theirs to decide."""
    await run.authz.require_change(
        org.user_id, "can_edit_any_task", f"project:{project_id}", visible="can_view_internal"
    )


# --- dependencies -----------------------------------------------------------


class How(Body):
    kind: Kind = Field(
        default="FS", description="From finish or start of the first to start or finish of this one"
    )
    lag_days: int = Field(default=0, ge=-1000, le=1000, description="In working days")


@router.put("/tasks/{task_id}/dependencies/{before_id}", operation_id="putDependency")
async def put_dependency(
    task_id: UUID, before_id: UUID, body: How, org: InOrg, run: Run
) -> Dependency:
    """Makes the task wait for another one of its project. Moves neither."""
    task = await readable(run, org, task_id)
    await _planner(run, org, task.project_id)
    new = Dependency(
        before_id=before_id, after_id=task_id, kind=body.kind, lag_days=body.lag_days
    )  # fmt: skip
    if before_id == task_id:
        raise Problem(422, "circular_dependency", "A task cannot wait for itself")
    async with work(run, org) as tx:
        return await dependencies.put(tx, task.project_id, new)


@router.delete(
    "/tasks/{task_id}/dependencies/{before_id}", status_code=204, operation_id="removeDependency"
)
async def remove_dependency(task_id: UUID, before_id: UUID, org: InOrg, run: Run) -> None:
    task = await readable(run, org, task_id)
    await _planner(run, org, task.project_id)
    async with work(run, org) as tx:
        await dependencies.remove(tx, task.project_id, task_id, before_id)


# --- repeating --------------------------------------------------------------


class NewRule(Body):
    """Every so many working days, weeks or months. Weeks and months are counted from the first
    task of the series."""

    unit: Unit
    every: int = Field(default=1, ge=1, le=99)
    weekdays: list[Annotated[int, Field(ge=0, le=6)]] = Field(
        default=[], max_length=7, description="For weeks: on which days. Monday is 0"
    )
    until: date | None = Field(default=None, description="None after this day")

    @model_validator(mode="after")
    def _days_for_weeks(self) -> Self:
        if (self.unit == "week") != bool(self.weekdays):
            raise ValueError("weekdays go with weeks, and only with weeks")
        return self

    def rule(self) -> Rule:
        return Rule(
            unit=self.unit, every=self.every, weekdays=sorted(set(self.weekdays)), until=self.until
        )  # fmt: skip


@router.put("/tasks/{task_id}/repeat", operation_id="repeatTask")
async def repeat_task(task_id: UUID, body: NewRule, org: InOrg, run: Run) -> Repeat:
    """Makes it come again. The next one is made the day before, from the newest in the series."""
    task = await readable(run, org, task_id)
    await _planner(run, org, task.project_id)
    async with work(run, org) as tx:
        return await repeats.put(tx, task.project_id, task_id, body.rule())


@router.delete("/tasks/{task_id}/repeat", status_code=204, operation_id="stopRepeating")
async def stop_repeating(task_id: UUID, org: InOrg, run: Run) -> None:
    """No more after those that are there."""
    task = await readable(run, org, task_id)
    await _planner(run, org, task.project_id)
    async with work(run, org) as tx:
        await repeats.stop(tx, task.project_id, task_id)


# --- schedule ---------------------------------------------------------------


class Moves(Body):
    moves: list[Move] = Field(
        max_length=bulk.MOST, description="None: only what the dependencies ask for"
    )

    @model_validator(mode="after")
    def _once_each(self) -> Self:
        if len({m.task_id for m in self.moves}) != len(self.moves):
            raise ValueError("move each task once")
        return self


class SavedMoves(Moves):
    token: str = Field(max_length=64, description="Of the preview")


@router.get("/projects/{project_id}/plan", operation_id="getPlan")
async def get_plan(project_id: UUID, org: InOrg, run: Run) -> ProjectPlan:
    await run.authz.require_read(org.user_id, "can_view_internal", f"project:{project_id}")
    async with work(run, org) as tx:
        return await plan.of_project(tx, project_id)


@router.post("/projects/{project_id}/schedule:preview", operation_id="previewSchedule")
async def preview_schedule(project_id: UUID, body: Moves, org: InOrg, run: Run) -> PlanPreview:
    """What else would shift. Saves nothing."""
    await _planner(run, org, project_id)
    async with work(run, org) as tx:
        return await plan.preview(tx, project_id, body.moves)


@router.post(
    "/projects/{project_id}/schedule", operation_id="saveSchedule", dependencies=MANY_AT_ONCE
)
async def save_schedule(
    project_id: UUID, body: SavedMoves, org: InOrg, run: Run, once: Repeatable
) -> Outcome:
    """All that the preview showed at once. It can be undone like any change to many tasks."""
    await _planner(run, org, project_id)
    async with work(run, org) as tx:
        return await once.run(
            tx, body, Outcome, lambda: bulk.save_plan(tx, project_id, body.moves, body.token)
        )


@router.post("/projects/{project_id}/baselines", status_code=204, operation_id="saveBaseline")
async def save_baseline(project_id: UUID, org: InOrg, run: Run) -> None:
    """Starting a project does this by itself. Before that, a lead or manager can."""
    await _planner(run, org, project_id)
    async with work(run, org) as tx:
        await hold(tx, project_id)
        if not await baselines.save(tx, project_id):
            raise Problem(409, "has_baseline", "This project has its baseline already")


# --- calendars --------------------------------------------------------------


class NewHoliday(Body):
    day: date
    name: str = Field(min_length=1, max_length=200)


class CalendarValues(Body):
    name: str = Field(min_length=1, max_length=100)
    weekdays: list[Annotated[int, Field(ge=0, le=6)]] = Field(
        min_length=1, max_length=7, description="Days people work. Monday is 0"
    )
    is_default: bool = False
    holidays: list[NewHoliday] = Field(default=[], max_length=calendars.MOST_HOLIDAYS)

    def values(self) -> calendars.Values:
        return calendars.Values(**self.model_dump())


@router.get("/calendars", operation_id="listCalendars")
async def list_calendars(org: InOrg, run: Run) -> list[WorkingCalendar]:
    await run.authz.require_read(org.user_id, "can_list_people", f"organization:{org.org_id}")
    async with work(run, org) as tx:
        return await calendars.every(tx)


@router.post("/calendars", status_code=201, operation_id="addCalendar")
async def add_calendar(
    body: CalendarValues, org: InOrg, run: Run, once: Repeatable
) -> WorkingCalendar:
    await _calendar_keeper(run, org)
    async with work(run, org) as tx:
        return await once.run(tx, body, WorkingCalendar, lambda: calendars.add(tx, body.values()))


@router.put("/calendars/{calendar_id}", operation_id="changeCalendar")
async def change_calendar(
    calendar_id: UUID, body: CalendarValues, org: InOrg, run: Run, version: Version
) -> WorkingCalendar:
    """No task moves. Plans that no longer fit say so."""
    await _calendar_keeper(run, org)
    try:
        async with work(run, org) as tx:
            return await calendars.change(tx, calendar_id, version, body.values())
    except Stale as e:
        raise conflict(e.current, e.version) from e


@router.delete("/calendars/{calendar_id}", status_code=204, operation_id="removeCalendar")
async def remove_calendar(calendar_id: UUID, org: InOrg, run: Run) -> None:
    """Projects that use it go by the default."""
    await _calendar_keeper(run, org)
    async with work(run, org) as tx:
        await calendars.remove(tx, calendar_id)


async def _calendar_keeper(run: Runtime, org: OrgContext) -> None:
    await run.authz.require_change(
        org.user_id, "can_administer", f"organization:{org.org_id}", visible="can_list_people"
    )
    # The permission engine may lag a moment behind a lost role. The database does not.
    await administrator(run, org)


@router.get("/holiday-countries", operation_id="listHolidayCountries")
async def list_holiday_countries(org: InOrg, run: Run) -> list[HolidayCountry]:
    await _calendar_keeper(run, org)
    return calendars.countries()


@router.get("/public-holidays", operation_id="listPublicHolidays")
async def list_public_holidays(
    org: InOrg, run: Run, country: Annotated[str, Query(max_length=10)],
    year: Annotated[int, Query(ge=2000, le=2100)],
    years: Annotated[int, Query(ge=1, le=10)] = 1,
    region: Annotated[str | None, Query(max_length=20)] = None,
) -> list[Holiday]:  # fmt: skip
    """To put into a calendar. Some are set by moon or decree, so check what comes back."""
    await _calendar_keeper(run, org)
    return calendars.public(country, region, range(year, year + years))


# --- time off ---------------------------------------------------------------


class NewTimeOff(Body):
    first_on: date
    last_on: date

    @model_validator(mode="after")
    def _in_order(self) -> Self:
        if self.last_on < self.first_on:
            raise ValueError("last_on is before first_on")
        if (self.last_on - self.first_on).days > 366:
            raise ValueError("at most a year at once")
        return self


async def _for(run: Runtime, org: OrgContext, user_id: UUID) -> None:
    """Everyone looks after their own, and administrators after anyone's."""
    if user_id == org.user_id:
        return
    await administrator(run, org)
    if user_id not in await roles_of(run, org.org_id, [user_id]):
        raise not_found()


@router.get("/members/{user_id}/time-off", operation_id="listTimeOff")
async def list_time_off(user_id: UUID, org: InOrg, run: Run) -> list[TimeOff]:
    await _for(run, org, user_id)
    async with work(run, org) as tx:
        return await calendars.time_off(tx, user_id)


@router.post("/members/{user_id}/time-off", status_code=201, operation_id="addTimeOff")
async def add_time_off(
    user_id: UUID, body: NewTimeOff, org: InOrg, run: Run, once: Repeatable
) -> TimeOff:
    """Only the dates. Plans take them into account, and nobody is told why."""
    await _for(run, org, user_id)
    async with work(run, org) as tx:
        return await once.run(
            tx, body, TimeOff,
            lambda: calendars.add_time_off(tx, user_id, body.first_on, body.last_on),
        )  # fmt: skip


@router.delete("/time-off/{time_off_id}", status_code=204, operation_id="removeTimeOff")
async def remove_time_off(time_off_id: UUID, org: InOrg, run: Run) -> None:
    async with work(run, org) as tx:
        who = await calendars.whose(tx, time_off_id)
    await _for(run, org, who)
    async with work(run, org) as tx:
        await calendars.remove_time_off(tx, time_off_id)
