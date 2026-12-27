"""Tasks that come again: the rule itself, and the job that makes the next one."""

from datetime import date, timedelta
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st
from sqlalchemy.ext.asyncio import create_async_engine

from core.kit.config import settings
from core.work import moving, repeats
from core.work.repeats import Rule, following, placed
from core.work.schedule import Calendar
from tests.test_planning import MONDAY, Desk, day, picked
from tests.world import World

days = st.dates(date(2025, 1, 1), date(2030, 12, 31))
calendars = st.builds(
    Calendar,
    st.frozensets(st.integers(0, 6), min_size=1),
    st.frozensets(st.dates(date(2026, 6, 1), date(2026, 7, 31)), max_size=20),
)


def rule(unit: Any, every: int = 1, weekdays: Any = (), until: date | None = None) -> Rule:
    return Rule(unit=unit, every=every, weekdays=sorted(weekdays), until=until)


# --- the rule ---------------------------------------------------------------


@given(days, st.integers(0, 400), st.integers(1, 9), st.frozensets(st.integers(0, 6), min_size=1))
def test_weeks_are_counted_from_the_first(
    first: date, later: int, every: int, weekdays: frozenset[int]
) -> None:
    after = first + timedelta(days=later)
    monday = first - timedelta(days=first.weekday())

    def fits(d: date) -> bool:
        return d.weekday() in weekdays and (d - monday).days // 7 % every == 0

    found = following(rule("week", every, weekdays), first, after, Calendar())
    assert found is not None
    assert found > after
    assert fits(found)
    # And none before it was passed over
    between = (found - after).days
    assert not any(fits(after + timedelta(days=n)) for n in range(1, between))


@given(days, st.integers(0, 800), st.integers(1, 24))
def test_months_keep_their_day(first: date, later: int, every: int) -> None:
    after = first + timedelta(days=later)
    found = following(rule("month", every), first, after, Calendar())
    assert found is not None
    assert found > after
    assert ((found.year - first.year) * 12 + found.month - first.month) % every == 0
    last_of_month = (found + timedelta(days=1)).month != found.month
    assert found.day == first.day or (found.day < first.day and last_of_month)


@given(calendars, days, st.integers(1, 9))
def test_days_are_working_days(calendar: Calendar, after: date, every: int) -> None:
    found = following(rule("day", every), after, after, calendar)
    assert found is not None
    assert calendar.works(found)
    gone = range(1, (found - after).days + 1)
    assert sum(calendar.works(after + timedelta(days=n)) for n in gone) == every


@given(calendars, days)
def test_a_day_off_gives_way_within_the_month(calendar: Calendar, on: date) -> None:
    there = placed(rule("month"), on, calendar)
    assert calendar.works(there)
    if any(
        calendar.works(on + timedelta(days=n))
        for n in range(31)
        if (on + timedelta(days=n)).month == on.month
    ):
        assert there >= on
        assert there.month == on.month
    assert placed(rule("week", 1, [on.weekday()]), on, calendar) == on


def test_nothing_after_the_last_day() -> None:
    until = date(2026, 3, 16)
    weekly = rule("week", 1, [0], until)
    assert following(weekly, MONDAY, MONDAY, Calendar()) == until
    assert following(weekly, MONDAY, until, Calendar()) is None


# --- through the API --------------------------------------------------------


class Series(Desk):
    today = MONDAY

    async def repeat(self, task: Any, want: int = 200, **how: Any) -> Any:
        body = {"unit": "week", "weekdays": [0]} | how
        return await self.call("PUT", f"tasks/{task['id']}/repeat", want, json=body)

    async def on(self, n: int) -> list[Any]:
        """The tasks there are once the job has run on that day, oldest first."""
        self.today = MONDAY + timedelta(days=n)
        relay = create_async_engine(settings().relay_database_url)
        await repeats.make_due(relay, self.world.run)
        await relay.dispose()
        found = await self.call(
            "GET", "tasks", params={"project_id": self.project, "limit": 100}
        )  # fmt: skip
        return sorted(found["items"], key=lambda t: t["number"])


@pytest.fixture
async def desk(world: World, monkeypatch: pytest.MonkeyPatch) -> Series:
    d = Series(world, await world.org("Repeats"))
    monkeypatch.setattr(repeats, "_today", lambda: d.today)
    await d.start("REP")
    return d


async def test_the_next_one_is_made_the_day_before(desk: Series) -> None:
    task = await desk.task("Report", 0, 1, estimate_secs=7200, priority=1)
    part = await desk.task("Numbers", 0, 0, parent_id=task["id"])
    made = await desk.repeat(task)
    assert made["next_on"] == day(7)
    assert len(await desk.on(5)) == 2
    done = next(
        s for s in (await desk.call("GET", f"projects/{desk.project}"))["statuses"]
        if s["category"] == "done"
    )  # fmt: skip
    await desk.change(task, status_id=done["id"])
    _, _, new, below = await desk.on(6)
    assert (new["title"], new["start_on"], new["due_on"]) == ("Report", day(7), day(8))
    assert (new["estimate_secs"], new["priority"]) == (7200, 1)
    assert new["status_id"] != done["id"]
    assert new["repeat_id"] == made["id"]
    assert (below["title"], below["parent_id"]) == ("Numbers", new["id"])
    assert (below["start_on"], below["due_on"], below["repeat_id"]) == (day(7), day(7), None)
    assert part["id"] != below["id"]
    # Once, however often the job runs
    assert len(await desk.on(6)) == 4
    assert (await desk.plan())["repeats"][0]["next_on"] == day(14)


async def test_changes_to_the_newest_carry_on(desk: Series) -> None:
    task = await desk.task("Call", None, 0)
    await desk.repeat(task)
    new = (await desk.on(6))[-1]
    assert (new["start_on"], new["due_on"]) == (None, day(7))
    await desk.change(new, title="Call the client")
    assert [t["title"] for t in await desk.on(13)] == ["Call", "Call the client", "Call the client"]


async def test_only_the_last_one_after_a_break(desk: Series) -> None:
    task = await desk.task("Backup", None, 0)
    await desk.repeat(task)
    path = f"projects/{desk.project}"

    async def status(to: str) -> None:
        now = await desk.call("GET", path)
        head = {"If-Match": f'"{now["version"]}"'}
        await desk.call("PATCH", path, json={"status": to}, headers=head)

    await status("on_hold")
    assert len(await desk.on(6)) == 1
    await status("active")
    assert [t["due_on"] for t in await desk.on(28)] == [day(0), day(28)]


async def test_a_series_ends(desk: Series) -> None:
    task = await desk.task("Course", None, 0)
    assert (await desk.repeat(task, until=day(7)))["next_on"] == day(7)
    assert len(await desk.on(6)) == 2
    assert (await desk.plan())["repeats"][0]["next_on"] is None
    assert len(await desk.on(13)) == 2
    # And goes on when the end is moved
    assert (await desk.repeat(task, until=day(21)))["next_on"] == day(14)
    assert len(await desk.on(13)) == 3


async def test_stopping_leaves_what_is_there(desk: Series) -> None:
    task = await desk.task("Check", None, 0)
    await desk.repeat(task)
    new = (await desk.on(6))[-1]
    await desk.call("DELETE", f"tasks/{new['id']}/repeat", 204)
    await desk.call("DELETE", f"tasks/{new['id']}/repeat", 404)
    assert [t["repeat_id"] for t in await desk.on(13)] == [None, None]
    seen = await desk.call("GET", f"tasks/{new['id']}/history")
    assert seen["items"][0]["field"] == "repeats"


async def test_a_deleted_series_stops(desk: Series) -> None:
    task = await desk.task("Gone", None, 0)
    await desk.repeat(task)
    await desk.call("DELETE", f"tasks/{task['id']}", 204)
    assert await desk.on(6) == []
    # In the trash it may still come back, and then go on
    await desk.call("POST", f"tasks/{task['id']}/restore")
    assert len(await desk.on(6)) == 2


async def test_the_first_of_the_month_stays_the_first(desk: Series) -> None:
    # The 1st of April 2026 is a Wednesday, of May a Friday, of August a Saturday
    task = await desk.task("Invoice", None, (date(2026, 7, 1) - MONDAY).days)
    await desk.repeat(task, unit="month", weekdays=[])
    new = (await desk.on((date(2026, 8, 2) - MONDAY).days))[-1]
    assert new["due_on"] == "2026-08-03"
    # Changing the rule does not make it the third
    again = await desk.repeat(new, unit="month", weekdays=[], every=2)
    assert again["next_on"] == "2026-09-01"


async def test_people_who_left_do_not_come_along(desk: Series, world: World) -> None:
    helper = await world.join(desk.org)
    members = f"projects/{desk.project}/members"
    await desk.call("POST", members, 201, json={"id": str(helper.id), "role": "contributor"})
    task = await desk.task("Handled", None, 0, owner_id=str(helper.id))
    await desk.repeat(task)
    await desk.call("DELETE", f"{members}/{helper.id}", 204)
    assert (await desk.on(6))[-1]["owner_id"] is None


async def test_what_cannot_repeat(desk: Series) -> None:
    loose = await desk.task("No date", None, None)
    assert (await desk.repeat(loose, 422))["code"] == "no_date"
    task = await desk.task("Dated", None, 0)
    for wrong in (
        {"weekdays": []}, {"unit": "month"}, {"every": 0}, {"weekdays": [7]}, {"unit": "year"},
    ):  # fmt: skip
        assert (await desk.repeat(task, 422, **wrong))["code"] == "invalid_request"


async def test_in_another_project_it_no_longer_repeats(desk: Series) -> None:
    task = await desk.task("Moving", None, 0)
    await desk.repeat(task)
    other = await desk.call("POST", "projects", 201, json={"name": "Other", "code": "OTH"})
    asked = {"task_ids": [task["id"]], "to_project_id": other["id"]}
    fit = await desk.call("POST", f"projects/{desk.project}/bulk-fit", json=asked)
    assert fit["repeating"] == 1


async def test_the_last_day_of_a_month_is_made_before_it(desk: Series) -> None:
    # 31 January 2027 is a Sunday, so the task goes to Friday the 29th
    first = (date(2026, 12, 31) - MONDAY).days
    t = await desk.task("Payroll", None, first)
    await desk.repeat(t, unit="month", weekdays=[])
    early, ready = ((date(2027, 1, d) - MONDAY).days for d in (27, 28))
    assert len(await desk.on(early)) == 1
    assert [x["due_on"] for x in await desk.on(ready)] == ["2026-12-31", "2027-01-29"]
    # Once is enough, and the next one is that of February
    assert len(await desk.on(ready + 3)) == 2


async def test_giving_way_does_not_pass_the_last_day(desk: Series) -> None:
    # 14 March 2026 is a Saturday, and the Monday after it lies past the end
    t = await desk.task("Invoice", None, (date(2026, 2, 14) - MONDAY).days)
    r = await desk.repeat(t, unit="month", weekdays=[], until="2026-03-15")
    assert r["next_on"] is None


async def test_a_weekend_shift_stays_a_weekend(desk: Series) -> None:
    on_call = await desk.task("On call", 5, 6)
    event = await desk.task("Event", 4, 6)
    await desk.repeat(on_call, weekdays=[5])
    await desk.repeat(event, weekdays=[4])
    found = {(x["title"], x["start_on"], x["due_on"]) for x in await desk.on(11)}
    assert ("On call", day(12), day(13)) in found
    assert ("Event", day(11), day(13)) in found


async def test_a_series_does_not_start_in_another_age(desk: Series) -> None:
    t = await desk.task("Old", None, -6 * 366)
    refused = await desk.repeat(t, 422, unit="day", weekdays=[])
    assert refused["code"] == "date_too_old"


async def test_a_series_too_large_to_copy_is_refused(desk: Series, monkeypatch: Any) -> None:
    monkeypatch.setattr(moving, "MOST", 2)
    root = await desk.task("Root", 0, 0)
    for n in range(2):
        await desk.task(f"Part {n}", 0, 0, parent_id=root["id"])
    assert (await desk.repeat(root, 422))["code"] == "too_many_tasks"


async def test_an_undone_move_joins_its_series_again(desk: Series) -> None:
    kept, ended = await desk.task("Kept", None, 0), await desk.task("Ended", None, 0)
    here = desk.project
    await desk.start("OTH")
    there, desk.project = desk.project, here
    done = []
    for t in (kept, ended):
        await desk.repeat(t)
        now = await desk.call("GET", f"tasks/{t['id']}")
        body = {"tasks": picked(now), "to_project_id": there}
        done.append(await desk.call("POST", f"projects/{here}/bulk-move", json=body))
    back = await desk.call("POST", f"bulk-changes/{done[0]['id']}/undo")
    assert back["skipped"] == []
    assert (await desk.call("GET", f"tasks/{kept['id']}"))["repeat_id"]
    # The job found nothing left of the other series, and ended it
    await desk.on(6)
    back = await desk.call("POST", f"bulk-changes/{done[1]['id']}/undo")
    assert [s["code"] for s in back["skipped"]] == ["partly"]
    assert (await desk.call("GET", f"tasks/{ended['id']}"))["repeat_id"] is None
