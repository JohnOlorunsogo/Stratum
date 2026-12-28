"""Which days are working days, and who is away when."""

from collections import defaultdict
from collections.abc import Collection, Sequence
from datetime import date
from uuid import UUID

import holidays
from pydantic import BaseModel
from sqlalchemy.exc import IntegrityError

from core.kit import audit
from core.kit.db import Tx
from core.kit.errors import Problem, not_found
from core.work import schedule
from core.work.base import Stale, org_of, read

MOST = 50
MOST_HOLIDAYS = 1_000


class Holiday(BaseModel):
    day: date
    name: str


class WorkingCalendar(BaseModel):
    id: UUID
    name: str
    # Monday is 0
    weekdays: list[int]
    is_default: bool
    holidays: list[Holiday]
    version: int


class TimeOff(BaseModel):
    id: UUID
    user_id: UUID
    first_on: date
    last_on: date


_CALENDAR = (
    "SELECT c.id, c.name, c.weekdays, c.is_default, c.version, coalesce((SELECT"
    "   jsonb_agg(jsonb_build_object('day', h.day, 'name', h.name) ORDER BY h.day)"
    "   FROM work.holiday h WHERE h.org_id = c.org_id AND h.calendar_id = c.id), '[]') AS holidays"
    " FROM work.calendar c WHERE c.org_id = :org"
)


async def every(tx: Tx) -> list[WorkingCalendar]:
    rows = await tx.all(f"{_CALENDAR} ORDER BY lower(name)", org=org_of(tx))
    return [read(WorkingCalendar, r) for r in rows]


async def of_project(tx: Tx, project_id: UUID) -> WorkingCalendar | None:
    """Its own, or else the default of the organization. Without either: Monday to Friday."""
    sql = (
        f"{_CALENDAR} AND (c.is_default OR c.id = (SELECT calendar_id"  # noqa: S608
        "   FROM work.project WHERE org_id = :org AND id = :p))"
        " ORDER BY c.is_default LIMIT 1"
    )
    row = await tx.one(sql, org=org_of(tx), p=project_id)
    return read(WorkingCalendar, row) if row else None


def engine(calendar: WorkingCalendar | None) -> schedule.Calendar:
    if calendar is None:
        return schedule.Calendar()
    return schedule.Calendar(
        frozenset(calendar.weekdays), frozenset(h.day for h in calendar.holidays)
    )


async def usual(tx: Tx) -> WorkingCalendar | None:
    """The default of the organization. Without one: Monday to Friday."""
    row = await tx.one(f"{_CALENDAR} AND c.is_default", org=org_of(tx))
    return read(WorkingCalendar, row) if row else None


async def away(tx: Tx, people: Collection[UUID]) -> dict[UUID, list[tuple[date, date]]]:
    out: dict[UUID, list[tuple[date, date]]] = defaultdict(list)
    if people:
        for r in await tx.all(
            "SELECT user_id, first_on, last_on FROM work.time_off"
            " WHERE org_id = :org AND user_id = ANY(:people) ORDER BY first_on",
            org=org_of(tx), people=list(people),
        ):  # fmt: skip
            out[r.user_id].append((r.first_on, r.last_on))
    return out


async def work_days(
    tx: Tx, project_id: UUID, spans: Sequence[tuple[date | None, date | None, UUID | None]]
) -> list[int | None]:
    """How many days of work each of these is, by its dates and its owner. None without dates, or
    when none of them is a working day."""
    dated = [(s or d, d or s, who) for s, d, who in spans]
    if not any(a for a, _, _ in dated):
        return [None] * len(spans)
    calendar = engine(await of_project(tx, project_id))
    gone = await away(tx, {who for a, _, who in dated if a and who})
    try:
        return [
            (schedule.working_days(a, b, calendar, gone.get(who, ()) if who else ()) or None)
            if a and b and a <= b
            else None
            for a, b, who in dated
        ]
    except schedule.TooFar as e:
        raise too_far() from e


def too_far() -> Problem:
    return Problem(422, "dates_too_far", "These dates are too far apart to plan with")


# --- calendars of the organization ------------------------------------------


class Values(BaseModel):
    name: str
    weekdays: list[int]
    is_default: bool
    holidays: list[Holiday]


async def add(tx: Tx, new: Values) -> WorkingCalendar:
    org = org_of(tx)
    if await tx.value("SELECT count(*) FROM work.calendar WHERE org_id = :org", org=org) >= MOST:
        raise Problem(422, "too_many_calendars", f"An organization has at most {MOST} calendars")
    calendar_id = await _save(
        tx,
        "INSERT INTO work.calendar (org_id, name, weekdays, is_default)"
        " VALUES (:org, :name, CAST(:weekdays AS smallint[]), :is_default) RETURNING id",
        new,
    )
    assert calendar_id is not None  # noqa: S101
    return await _done(tx, calendar_id, new, "calendar.created")


async def change(tx: Tx, calendar_id: UUID, version: int, new: Values) -> WorkingCalendar:
    now = await _get(tx, calendar_id)
    saved = now.version == version and await _save(
        tx,
        "UPDATE work.calendar SET name = :name, weekdays = CAST(:weekdays AS smallint[]),"
        " is_default = :is_default, version = version + 1"
        " WHERE org_id = :org AND id = :id AND version = :version RETURNING id",
        new, id=calendar_id, version=version,
    )  # fmt: skip
    if not saved:
        now = await _get(tx, calendar_id)
        raise Stale(now, now.version)
    return await _done(tx, calendar_id, new, "calendar.changed")


async def remove(tx: Tx, calendar_id: UUID) -> None:
    """Projects that used it go by the default from now on."""
    if not await tx.run(
        "DELETE FROM work.calendar WHERE org_id = :org AND id = :id",
        org=org_of(tx), id=calendar_id,
    ):  # fmt: skip
        raise not_found()
    await audit.record(tx, "calendar.removed", target=calendar_id, kind="calendar")


async def _get(tx: Tx, calendar_id: UUID) -> WorkingCalendar:
    row = await tx.one(f"{_CALENDAR} AND c.id = :id", org=org_of(tx), id=calendar_id)
    if row is None:
        raise not_found()
    return read(WorkingCalendar, row)


async def _save(tx: Tx, statement: str, new: Values, **more: object) -> UUID | None:
    if new.is_default:
        await tx.run(
            "UPDATE work.calendar SET is_default = false, version = version + 1"
            " WHERE org_id = :org AND is_default AND id IS DISTINCT FROM CAST(:id AS uuid)",
            org=org_of(tx), id=more.get("id"),
        )  # fmt: skip
    try:
        found: UUID | None = await tx.value(
            statement, org=org_of(tx), name=new.name, weekdays=sorted(set(new.weekdays)),
            is_default=new.is_default, **more,
        )  # fmt: skip
        return found
    except IntegrityError as e:
        if "calendar_name" in str(e.orig):
            raise Problem(409, "name_taken", "Another calendar has this name") from e
        if "calendar_default" in str(e.orig):
            raise Problem(409, "changed", "Someone else changed the default just now") from e
        raise


async def _done(
    tx: Tx, calendar_id: UUID, new: Values, action: audit.Action
) -> WorkingCalendar:  # fmt: skip
    org = org_of(tx)
    await tx.run(
        "DELETE FROM work.holiday WHERE org_id = :org AND calendar_id = :id",
        org=org,
        id=calendar_id,
    )
    # Two names for one day become one
    days: dict[date, str] = {}
    for h in new.holidays:
        days[h.day] = f"{days[h.day]}, {h.name}"[:200] if h.day in days else h.name
    await tx.run(
        "INSERT INTO work.holiday (org_id, calendar_id, day, name)"
        " SELECT :org, :id, * FROM unnest(CAST(:days AS date[]), CAST(:names AS text[]))",
        org=org, id=calendar_id, days=list(days), names=list(days.values()),
    )  # fmt: skip
    await audit.record(tx, action, target=calendar_id, kind="calendar")
    return await _get(tx, calendar_id)


# --- public holidays --------------------------------------------------------


class HolidayCountry(BaseModel):
    code: str
    # Parts of it with holidays of their own
    regions: list[str]


def countries() -> list[HolidayCountry]:
    found = holidays.list_supported_countries(include_aliases=False)
    return [HolidayCountry(code=c, regions=list(regions)) for c, regions in sorted(found.items())]


def public(country: str, region: str | None, years: range) -> list[Holiday]:
    try:
        found = holidays.country_holidays(country, subdiv=region, years=years)
    except NotImplementedError as e:
        raise Problem(422, "unknown_country", "There are no holidays for this place") from e
    return [Holiday(day=d, name=n[:200]) for d, n in sorted(found.items())]


# --- time off ---------------------------------------------------------------

_MOST_OFF = 500


async def time_off(tx: Tx, user_id: UUID) -> list[TimeOff]:
    """The newest first."""
    rows = await tx.all(
        "SELECT id, user_id, first_on, last_on FROM work.time_off"
        " WHERE org_id = :org AND user_id = :who ORDER BY first_on DESC, id LIMIT :most",
        org=org_of(tx), who=user_id, most=_MOST_OFF,
    )  # fmt: skip
    return [read(TimeOff, r) for r in rows]


async def add_time_off(tx: Tx, user_id: UUID, first_on: date, last_on: date) -> TimeOff:
    row = await tx.one(
        "INSERT INTO work.time_off (org_id, user_id, first_on, last_on, created_by)"
        " SELECT :org, :who, :first, :last, :by WHERE (SELECT count(*) FROM work.time_off"
        "   WHERE org_id = :org AND user_id = :who) < :most"
        " RETURNING id, user_id, first_on, last_on",
        org=org_of(tx), who=user_id, first=first_on, last=last_on, by=tx.user_id, most=_MOST_OFF,
    )  # fmt: skip
    if row is None:
        raise Problem(422, "too_much_time_off", f"At most {_MOST_OFF} entries fit. Remove old ones")
    return read(TimeOff, row)


async def whose(tx: Tx, time_off_id: UUID) -> UUID:
    found: UUID | None = await tx.value(
        "SELECT user_id FROM work.time_off WHERE org_id = :org AND id = :id",
        org=org_of(tx), id=time_off_id,
    )  # fmt: skip
    if found is None:
        raise not_found()
    return found


async def remove_time_off(tx: Tx, time_off_id: UUID) -> None:
    await tx.run(
        "DELETE FROM work.time_off WHERE org_id = :org AND id = :id",
        org=org_of(tx), id=time_off_id,
    )  # fmt: skip
