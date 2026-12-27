"""The scheduling engine, against rules and against a slow version written another way."""

import os
import time
from collections.abc import Mapping
from datetime import date, timedelta
from uuid import UUID

from hypothesis import given, settings
from hypothesis import strategies as st

from core.work.schedule import Calendar, Dates, Item, Kind, Link, circle, plan, working_days

MON = date(2027, 3, 1)
DAY = timedelta(days=1)
A, B, C, D, E = (UUID(int=n) for n in range(1, 6))
OWNER = UUID(int=99)


def on(n: int) -> date:
    """Days after Monday 1 March."""
    return MON + n * DAY


def task(id_: UUID, start: int, due: int, **more: object) -> Item:
    return Item(id_, on(start), on(due), **more)  # type: ignore[arg-type]


def test_a_task_waits_for_the_one_before_it() -> None:
    # Monday to Wednesday, then Tuesday to Wednesday must become Thursday to Friday
    found = plan([task(A, 0, 2), task(B, 1, 2)], [Link(A, B)])
    assert found.changed == {B: (on(3), on(4))}
    assert found.critical == {A, B}
    assert found.ends_on == on(4)


def test_a_weekend_and_a_holiday_are_skipped() -> None:
    friday_off = Calendar(holidays=frozenset({on(4)}))
    found = plan([task(A, 0, 2), task(B, 1, 2)], [Link(A, B)], friday_off)
    assert found.changed == {B: (on(3), on(7))}


def test_each_kind_of_link_and_its_lag() -> None:
    first, second = task(A, 0, 3), task(B, 0, 1)
    said: dict[tuple[Kind, int], tuple[int, int] | None] = {
        ("FS", 0): (4, 7),
        ("FS", -1): (3, 4),
        ("FS", 2): (8, 9),
        ("SS", 0): None,
        ("SS", 1): (1, 2),
        ("FF", 0): (2, 3),
        ("FF", 1): (3, 4),
        ("SF", 0): None,
        ("SF", 4): (2, 3),
    }
    for (kind, lag), dates in said.items():
        found = plan([first, second], [Link(A, B, kind, lag)]).changed
        assert found == ({B: (on(dates[0]), on(dates[1]))} if dates else {}), (kind, lag)


def test_nothing_is_pulled_earlier() -> None:
    assert plan([task(A, 0, 0), task(B, 8, 9)], [Link(A, B)]).changed == {}


def test_a_milestone_falls_on_the_day_the_work_ends() -> None:
    mark = task(B, 0, 0, milestone=True)
    found = plan([task(A, 0, 2), mark, task(C, 0, 0)], [Link(A, B), Link(B, C)])
    assert found.changed == {B: (on(2), on(2)), C: (on(3), on(3))}


def test_time_off_makes_a_task_longer_only_for_its_owner() -> None:
    away = {OWNER: [(on(8), on(9))]}
    moved = {A: (on(7), on(9))}
    # Three days from the 8th, of which two are off, is one day of work: as wished
    assert plan([task(A, 0, 2, owner=OWNER)], [], away=away, moves=moved).changed == moved
    # Pushed there by a link, all three days have to fit
    items = [task(B, 0, 4), task(A, 0, 2, owner=OWNER)]
    assert plan(items, [Link(B, A)], away=away).changed == {A: (on(7), on(11))}
    assert plan([items[0], task(A, 0, 2)], [Link(B, A)], away=away).changed == {A: (on(7), on(9))}


def test_time_off_entered_later_stretches_a_task_that_no_longer_fits() -> None:
    known = task(A, 0, 2, owner=OWNER, days=3)
    assert plan([known], [], away={OWNER: [(on(1), on(1))]}).changed == {A: (on(0), on(3))}


def test_done_work_stays_and_holds_back_and_cancelled_work_does_not() -> None:
    late = task(B, 0, 0)
    assert plan([task(A, 0, 1, state="done"), late], [Link(A, B)]).changed == {B: (on(2), on(2))}
    assert plan([task(A, 0, 1, state="cancelled"), late], [Link(A, B)]).changed == {}
    fixed = task(B, 0, 0, state="done")
    assert plan([task(A, 0, 1), fixed], [Link(A, B)]).changed == {}


def test_subtasks_move_along_with_their_parent_and_stretch_it() -> None:
    items = [task(A, 0, 4), task(B, 1, 1, parent=A), task(C, 3, 4, parent=A)]
    earlier = plan([task(A, 7, 11), task(B, 8, 8, parent=A)], [], moves={A: (on(0), on(4))})
    assert earlier.changed == {A: (on(0), on(4)), B: (on(1), on(1))}
    by_hand = plan(items, [], moves={A: (on(1), on(7))})
    assert by_hand.changed == {
        A: (on(1), on(7)), B: (on(2), on(2)), C: (on(4), on(7)),
    }  # fmt: skip
    pushed = plan([*items, task(D, 0, 0)], [Link(D, A)])
    assert pushed.changed == by_hand.changed
    stretched = plan(items, [Link(B, C, lag=3)])
    assert stretched.changed == {A: (on(0), on(8)), C: (on(7), on(8))}


def test_a_parent_without_dates_lies_where_its_subtasks_do() -> None:
    items = [Item(A), task(B, 0, 1, parent=A), task(C, 2, 3, parent=A), task(D, 0, 0)]
    assert plan(items, [Link(A, D)]).changed == {D: (on(4), on(4))}
    assert plan(items, [Link(D, A)]).changed == {B: (on(1), on(2)), C: (on(3), on(4))}


def test_open_dates_stay_open() -> None:
    items = [task(A, 0, 0), Item(B, due=on(0)), Item(C, start=on(0)), Item(D)]
    found = plan(items, [Link(A, B), Link(A, C), Link(A, D)])
    assert found.changed == {B: (None, on(1)), C: (on(1), None)}


def test_circles_are_found_also_through_parents() -> None:
    nobody = dict.fromkeys((A, B, C))
    assert circle(nobody, [Link(A, B), Link(B, C)]) is None
    assert set(circle(nobody, [Link(A, B), Link(B, C), Link(C, A)]) or ()) == {A, B, C}
    assert circle(nobody, [Link(A, A)]) == [A]
    under = {A: None, B: A, C: None}
    assert set(circle(under, [Link(A, B)]) or ()) == {A, B}
    assert set(circle(under, [Link(B, A)]) or ()) == {A, B}
    assert circle(under, [Link(A, C)]) is None
    assert set(circle(under, [Link(A, C), Link(C, B)]) or ()) == {A, B, C}


def test_a_circle_that_slipped_in_changes_nothing() -> None:
    found = plan([task(A, 0, 0), task(B, 0, 0)], [Link(A, B), Link(B, A)])
    assert (found.changed, found.circular) == ({}, {A, B})


def test_days_of_work() -> None:
    assert working_days(on(0), on(6), Calendar()) == 5
    assert working_days(on(5), on(6), Calendar()) == 0
    assert working_days(on(0), on(4), Calendar(), [(on(1), on(2))]) == 3


# --- random plans ---

KINDS: tuple[Kind, ...] = ("FS", "SS", "FF", "SF")


@st.composite
def plans(draw: st.DrawFn) -> tuple[list[Item], list[Link], Calendar, Mapping[UUID, list[Dates]]]:
    count = draw(st.integers(1, 8))
    items = []
    for n in range(count):
        start = draw(st.integers(0, 20))
        flat = draw(st.booleans()) and draw(st.booleans())
        items.append(
            Item(
                UUID(int=n + 1), on(start), on(start if flat else start + draw(st.integers(0, 6))),
                milestone=flat,
                state=draw(st.sampled_from(["open"] * 6 + ["done", "cancelled"])),
                owner=draw(st.sampled_from([None, OWNER])),
            )
        )  # fmt: skip
    # Only forward, so there is never a circle
    links = [
        Link(
            items[a].id, items[b].id, draw(st.sampled_from(KINDS)), draw(st.integers(-2, 3))
        )
        for a in range(count)
        for b in range(a + 1, count)
        if draw(st.integers(0, 2)) == 0
    ]  # fmt: skip
    week = draw(st.sampled_from([range(5), range(7), (0, 1, 2, 3), (6, 0, 1, 2, 3)]))
    holidays = draw(st.frozensets(st.integers(0, 40).map(on), max_size=4))
    gone = draw(st.integers(0, 30))
    away = {OWNER: [(on(gone), on(gone + draw(st.integers(0, 5))))]} if draw(st.booleans()) else {}
    return items, links, Calendar(frozenset(week), holidays), away  # type: ignore[return-value]


def slowly(
    items: list[Item], links: list[Link], calendar: Calendar, away: Mapping[UUID, list[Dates]]
) -> dict[UUID, tuple[date, date]]:
    """Look at every link again and again, moving one task by one day at a time."""

    def free(day: date, who: UUID | None) -> bool:
        times = away.get(who, []) if who else []
        return calendar.works(day) and not any(a <= day <= b for a, b in times)  # type: ignore[operator]

    def after(day: date) -> date:
        """The first working day from here."""
        while not calendar.works(day):
            day += DAY
        return day

    def lagged(day: date, lag: int) -> date:
        step = DAY if lag > 0 else -DAY
        for _ in range(abs(lag)):
            day += step
            while not calendar.works(day):
                day += step
        return day

    at = {i.id: (i.start, i.due) for i in items}
    work = {}
    for i in items:
        assert i.start
        assert i.due
        span = [i.start + n * DAY for n in range((i.due - i.start).days + 1)]
        work[i.id] = max(1, sum(free(d, i.owner) for d in span))
    by_id = {i.id: i for i in items}

    def later(i: Item) -> None:
        start, due = at[i.id]
        assert start
        assert due
        if i.milestone:
            day = after(due + DAY)
            at[i.id] = (day, day)
            return
        # From the next day that the owner works
        day = after(start) + DAY if calendar.works(start) else after(start)
        while not free(day, i.owner):
            day += DAY
        begin, left = day, work[i.id]
        while True:
            left -= free(day, i.owner)
            if left == 0:
                break
            day += DAY
        at[i.id] = (begin, max(day, due))

    def edge(i: Item, end: bool) -> date:
        """The working day that begins where this end lies."""
        start, due = at[i.id]
        assert start
        assert due
        return after(due + DAY) if end or i.milestone else after(start)

    changing = True
    while changing:
        changing = False
        for link in links:
            first, second = by_id[link.before], by_id[link.after]
            if first.state == "cancelled" or second.state != "open":
                continue
            needed = lagged(edge(first, link.kind[0] == "F"), link.lag)
            while edge(second, link.kind[1] == "F") < needed:
                later(second)
                changing = True
    return {t: d for t, d in at.items() if d != (by_id[t].start, by_id[t].due)}  # type: ignore[misc]


@given(plans())
@settings(max_examples=400, deadline=None)
def test_the_same_as_moving_one_day_at_a_time(
    made: tuple[list[Item], list[Link], Calendar, Mapping[UUID, list[Dates]]],
) -> None:
    items, links, calendar, away = made
    assert plan(items, links, calendar, away).changed == slowly(items, links, calendar, away)  # type: ignore[arg-type]


@given(plans())
@settings(max_examples=300, deadline=None)
def test_slack_is_how_far_a_task_can_slip(
    made: tuple[list[Item], list[Link], Calendar, Mapping[UUID, list[Dates]]],
) -> None:
    items, links, calendar, _ = made
    idle = {i.id for i in items if working_days(i.start, i.due, calendar) == 0}  # type: ignore[arg-type]
    # The one case where it is only nearly right
    links = [k for k in links if k.kind[1] == "S" or k.after not in idle]
    first = plan(items, links, calendar)
    settled = [
        Item(i.id, *first.changed.get(i.id, (i.start, i.due)), milestone=i.milestone, state=i.state)
        for i in items
    ]
    now = plan(settled, links, calendar)
    assert now.changed == {}

    def ends_after_slipping(i: Item, days: int) -> date | None:
        def slip(day: date | None) -> date:
            assert day
            for _ in range(days):
                day += DAY
                while not calendar.works(day):
                    day += DAY
            return day

        return plan(settled, links, calendar, moves={i.id: (slip(i.start), slip(i.due))}).ends_on

    for i in settled:
        # Dates outside working days have no exact place among them
        if i.state != "open" or not (calendar.works(i.start) and calendar.works(i.due)):  # type: ignore[arg-type]
            continue
        room = now.slack[i.id]
        assert ends_after_slipping(i, room) == now.ends_on
        assert ends_after_slipping(i, room + 1) != now.ends_on


def test_two_thousand_tasks_in_a_moment() -> None:
    items = [
        Item(
            UUID(int=n + 1), on(n % 400), on(n % 400 + 3), owner=OWNER if n % 3 else None,
            parent=UUID(int=n - n % 10 + 1) if n % 10 else None,
        )
        for n in range(2000)
    ]  # fmt: skip
    links = [Link(UUID(int=n + 1), UUID(int=n + 2)) for n in range(1999) if n % 10 not in (0, 9)]
    links += [Link(UUID(int=n + 1), UUID(int=n + 11)) for n in range(0, 1990, 10)]
    assert circle({i.id: i.parent for i in items}, links) is None
    away = {OWNER: [(on(n), on(n + 4)) for n in range(0, 3000, 90)]}
    times = []
    # The best of three: the hosted machine now and then does something else for a while
    for _ in range(3):
        began = time.process_time()
        found = plan(items, links, away=away)
        times.append(time.process_time() - began)
    took = min(times)
    assert len(found.changed) > 1500
    # A fifth of what the whole request may take. The hosted machine is about half as fast
    limit = 0.3 if os.environ.get("CI") else 0.1
    assert took < limit, f"{took * 1000:.0f} ms"
