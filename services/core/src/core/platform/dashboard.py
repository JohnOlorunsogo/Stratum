"""How the whole organization stands, for its owners and administrators.

Owners see all of it. Administrators see the parts that the owners share with them, and nothing of
the rest leaves the server. Nobody sees a figure about one person: hours and timesheets are added up
by team, and a team that is too small is counted with the others.
"""

from collections.abc import Collection, Iterable, Mapping
from datetime import date, datetime, timedelta
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel

from core.identity.public import FirmPeople, ToDo, WaysIn
from core.kit import audit
from core.kit.db import Tx
from core.time_budget.public import BudgetUse, ClientBill, PersonHours, SheetStanding
from core.work.public import Days, Milestone, Standing, WeekOfWork

# Fewer than this, and a figure about a team says something about a person
FEWEST = 3
A_DAY = 8 * 3600
WEEKS, HOUR_WEEKS, WEEKS_AHEAD = 12, 4, 5

Budgets = Literal["off", "percent", "amounts"]


# --- what administrators see ------------------------------------------------


class Shared(BaseModel):
    """The parts of the dashboard that administrators see. The same for all of them."""

    presence: bool = True
    sign_in: bool = True
    timesheets: bool = True
    hours: bool = False
    projects: bool = True
    weeks: bool = True
    milestones: bool = True
    waiting: bool = False
    # In the list of projects, so without that list there are none
    budgets: Budgets = "off"
    to_bill: bool = False


# Their own work is with the administrators, so it is not on this one
OWNERS = Shared(
    presence=False, sign_in=False, timesheets=False, hours=True, projects=True, weeks=True,
    milestones=True, waiting=True, budgets="amounts", to_bill=True,
)  # fmt: skip
_PARTS = tuple(Shared.model_fields)


class Sharing(Shared):
    # 0 until an owner changes something
    version: int


async def sharing(tx: Tx) -> Sharing:
    row = await tx.one(
        f"SELECT {', '.join(_PARTS)}, version FROM platform.dashboard_sharing"  # noqa: S608
        " WHERE org_id = :org",
        org=tx.org_id,
    )
    return Sharing.model_validate(row, from_attributes=True) if row else Sharing(version=0)


async def share(tx: Tx, version: int, values: Mapping[str, Any]) -> Sharing | None:
    """None when someone else changed it first."""
    assert tx.org_id is not None  # noqa: S101
    now = await sharing(tx)
    if now.version != version:
        return None
    changed = [k for k in _PARTS if k in values and getattr(now, k) != values[k]]
    if not changed:
        return now
    after = now.model_copy(update={k: values[k] for k in changed} | {"version": version + 1})
    # Two owners at once: the second one finds a version it does not expect
    saved = await tx.run(
        f"INSERT INTO platform.dashboard_sharing AS d (org_id, version, {', '.join(_PARTS)})"  # noqa: S608
        f" VALUES (:org, :version, {', '.join(f':{p}' for p in _PARTS)})"
        " ON CONFLICT (org_id) DO UPDATE SET version = excluded.version, changed_at = now(),"
        f"  {', '.join(f'{p} = excluded.{p}' for p in _PARTS)}"
        " WHERE d.version = excluded.version - 1",
        org=tx.org_id, **after.model_dump(),
    )  # fmt: skip
    if not saved:
        return None
    await audit.record(
        tx, "dashboard.changed", target=tx.org_id, kind="organization",
        **{k: str(values[k]).lower() for k in changed},
    )  # fmt: skip
    return after


# --- the dashboard ----------------------------------------------------------


class ProjectLine(BaseModel):
    id: UUID
    name: str
    client: str | None
    status: Literal["planned", "active", "on_hold", "completed"]
    health: Literal["on_track", "at_risk", "off_track"] | None
    # How much of the time between its dates is over, in percent
    gone: int | None
    tasks: int
    tasks_done: int
    late: int
    # What its client has to answer
    waiting: int


class WaitingClient(BaseModel):
    client_id: UUID | None
    client: str | None
    count: int
    # The oldest
    since: datetime


class TeamHours(BaseModel):
    # Null: everyone who is in no team, or in one that is too small to show
    team: str | None
    people: int
    billable_seconds: int
    other_seconds: int
    # Eight hours for each working day, without holidays and time off
    available_seconds: int


class Hours(BaseModel):
    first_on: date
    last_on: date
    # Someone in two teams counts in both, and here once
    billable_seconds: int
    other_seconds: int
    teams: list[TeamHours]


class TeamSheets(BaseModel):
    team: str | None
    approved: int
    submitted: int
    not_sent: int
    # They logged no time in that week
    no_time: int


class Day(BaseModel):
    day: date
    holiday: str | None


class TeamPresence(BaseModel):
    team: str | None
    people: int
    # On each of the days
    here: list[int]


class Presence(BaseModel):
    days: list[Day]
    teams: list[TeamPresence]


class Dashboard(BaseModel):
    """A part that is null is not shared with administrators, or not on the page of owners."""

    people: int
    # Private projects that go on, and that the reader is not on
    left_out: int
    to_do: list[ToDo] | None
    presence: Presence | None
    sign_in: WaysIn | None
    timesheets: list[TeamSheets] | None
    hours: Hours | None
    projects: list[ProjectLine] | None
    weeks: list[WeekOfWork] | None
    milestones: list[Milestone] | None
    waiting: list[WaitingClient] | None


class DashboardMoney(BaseModel):
    budgets: list[BudgetUse] | None
    to_bill: list[ClientBill] | None


type Group = tuple[str | None, set[UUID]]


def monday(day: date) -> date:
    return day - timedelta(days=day.weekday())


def groups(people: FirmPeople, fewest: int = 1) -> list[Group]:
    """The teams, and everyone who is in none of these together."""
    found: list[Group] = [(t.name, t.people) for t in people.teams if len(t.people) >= fewest]
    rest = people.joined.keys() - set[UUID]().union(*(p for _, p in found))
    return [*found, (None, rest)] if len(rest) >= fewest else found


def gone(p: Standing, today: date) -> int | None:
    if p.start_on is None or p.due_on is None:
        return None
    # The last day counts whole
    whole = (p.due_on - p.start_on).days + 1
    return min(max(100 * (today - p.start_on).days // whole, 0), 100)


def waiting(
    projects: Iterable[Standing], turns: Mapping[UUID, tuple[UUID, datetime]]
) -> list[WaitingClient]:
    """By client, who waits longest first. `turns` has each thing with its project."""
    of = {p.id: p for p in projects}
    found: dict[UUID | None, WaitingClient] = {}
    for project_id, since in turns.values():
        p = of[project_id]
        w = found.setdefault(
            p.client_id, WaitingClient(client_id=p.client_id, client=p.client, count=0, since=since)
        )
        w.count += 1
        w.since = min(w.since, since)
    return sorted(found.values(), key=lambda w: w.since)


def hours(
    people: FirmPeople, worked: Collection[PersonHours], days: Days, first: date, last: date
) -> Hours:
    by = {w.user_id: w for w in worked}
    working = {d for d, holiday in days.days.items() if holiday is None}

    def available(who: UUID) -> int:
        since = people.joined[who].date()
        return A_DAY * sum(d >= since for d in working - days.away.get(who, set()))

    shown = groups(people, FEWEST)
    mine = [by[u] for u in set[UUID]().union(*(p for _, p in shown)) if u in by]
    return Hours(
        first_on=first, last_on=last,
        billable_seconds=sum(w.billable_seconds for w in mine),
        other_seconds=sum(w.other_seconds for w in mine),
        teams=[
            TeamHours(
                team=name, people=len(who),
                billable_seconds=sum(by[u].billable_seconds for u in who if u in by),
                other_seconds=sum(by[u].other_seconds for u in who if u in by),
                available_seconds=sum(map(available, who)),
            )
            for name, who in shown
        ],
    )  # fmt: skip


def timesheets(people: FirmPeople, sheets: Mapping[UUID, SheetStanding]) -> list[TeamSheets]:
    found = []
    for name, who in groups(people, FEWEST):
        each = [sheets.get(u) for u in who]
        found.append(
            TeamSheets(
                team=name, approved=each.count("approved"), submitted=each.count("submitted"),
                not_sent=each.count("open"), no_time=each.count(None),
            )
        )  # fmt: skip
    return found


def presence(people: FirmPeople, days: Days) -> Presence:
    return Presence(
        days=[Day(day=d, holiday=holiday) for d, holiday in days.days.items()],
        teams=[
            TeamPresence(
                team=name, people=len(who),
                here=[sum(d not in days.away.get(u, set()) for u in who) for d in days.days],
            )
            for name, who in groups(people)
            if who
        ],
    )  # fmt: skip
