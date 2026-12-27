"""When tasks can happen, given what waits for what. Nothing here reads or writes anything.

Days are counted on an axis of the project's working days. A task lies from the start of its first
day to the end of its last, and a milestone is a point at the end of its day. So work that waits for
a milestone begins on the next working day.

Tasks are only ever moved later. One that is done stays where it is and still holds others back.
A cancelled one holds nothing back.
"""

from bisect import bisect_left
from collections import defaultdict, deque
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date
from typing import Literal
from uuid import UUID

# From which end of the first to which end of the second: finish to start, and so on
Kind = Literal["FS", "SS", "FF", "SF"]
State = Literal["open", "done", "cancelled"]
Dates = tuple[date | None, date | None]

# A plan reaching further than this is a mistake, not a plan
_MOST_DAYS = 366 * 150


class TooFar(Exception):
    """The plan would reach beyond any sensible date."""


@dataclass(frozen=True, slots=True)
class Item:
    id: UUID
    start: date | None = None
    due: date | None = None
    # Working days it takes. Counted from its dates if not known
    days: int | None = None
    milestone: bool = False
    state: State = "open"
    owner: UUID | None = None
    parent: UUID | None = None


@dataclass(frozen=True, slots=True)
class Link:
    before: UUID
    after: UUID
    kind: Kind = "FS"
    # In working days of the project. Less than zero is a lead
    lag: int = 0


@dataclass(frozen=True, slots=True)
class Calendar:
    # Monday is 0
    weekdays: frozenset[int] = frozenset(range(5))
    holidays: frozenset[date] = frozenset()

    def works(self, day: date) -> bool:
        return day.weekday() in self.weekdays and day not in self.holidays


@dataclass(frozen=True, slots=True)
class Plan:
    # Only of tasks whose dates change, wished moves included
    changed: dict[UUID, Dates]
    # Working days a task can slip before the end does. Only of open tasks with dates
    slack: dict[UUID, int]
    # Tasks that wait for each other, or for one that does. They stay where they are
    circular: set[UUID]
    ends_on: date | None

    @property
    def critical(self) -> set[UUID]:
        return {t for t, days in self.slack.items() if days <= 0}


class Ruler:
    """Working days counted from one day. That day is 0, or the next working day if it is none."""

    def __init__(self, calendar: Calendar, origin: date) -> None:
        self._calendar, self._origin = calendar, origin.toordinal()
        self._ahead, self._behind = list[int](), list[int]()
        self._up, self._down = self._origin, self._origin - 1

    def _more(self, step: Literal[1, -1]) -> None:
        at = self._up if step == 1 else self._down
        if not 1 <= at <= date.max.toordinal() or abs(at - self._origin) > _MOST_DAYS:
            raise TooFar
        if self._calendar.works(date.fromordinal(at)):
            (self._ahead if step == 1 else self._behind).append(at)
        if step == 1:
            self._up += 1
        else:
            self._down -= 1

    def day(self, number: int) -> date:
        found, at = (self._ahead, number) if number >= 0 else (self._behind, -number - 1)
        while len(found) <= at:
            self._more(1 if number >= 0 else -1)
        return date.fromordinal(found[at])

    def first(self, day: date) -> int:
        """The number of the first working day from this one."""
        wanted = day.toordinal()
        if wanted >= self._origin:
            while not self._ahead or self._ahead[-1] < wanted:
                self._more(1)
            return bisect_left(self._ahead, wanted)
        while self._down >= wanted:
            self._more(-1)
        return -sum(d >= wanted for d in self._behind)

    def last(self, day: date) -> int:
        """The number of the last working day up to this one."""
        return self.first(date.fromordinal(day.toordinal() + 1)) - 1


class _Axis:
    """Working days by number."""

    def __init__(self, calendar: Calendar, first: int, last: int) -> None:
        if not calendar.weekdays:
            raise ValueError("A calendar needs a working day")
        if last - first > _MOST_DAYS:
            raise TooFar
        self._calendar = calendar
        # Room before the first date, for what moves earlier along with its parent
        self._next = max(1, first - 2 * (last - first) - 400)
        self._end = last + _MOST_DAYS
        self._days: list[int] = []

    def _more(self) -> None:
        if self._next > min(self._end, date.max.toordinal()):
            raise TooFar
        day = date.fromordinal(self._next)
        if self._calendar.works(day):
            self._days.append(self._next)
        self._next += 1

    def at(self, ordinal: int) -> int:
        """The number of the first working day from this one."""
        while not self._days or self._days[-1] < ordinal:
            self._more()
        return bisect_left(self._days, ordinal)

    def day(self, number: int) -> int:
        while len(self._days) <= number:
            self._more()
        return self._days[max(0, number)]


@dataclass(slots=True)
class _Node:
    """A task, or one end of a task with subtasks: those can stretch."""

    task: UUID
    start: int
    end: int
    fixed: bool
    # What it was before links were looked at
    was: tuple[int, int] = (0, 0)
    days: int = 1
    days_known: bool = False
    milestone: bool = False
    off: frozenset[int] = frozenset()
    not_before: int | None = None
    not_done_before: int | None = None


_Key = tuple[UUID, int]


@dataclass(slots=True)
class _Edge:
    # Which end of the first, which end of the second, and how far apart
    source: _Key
    target: _Key
    from_end: bool
    to_end: bool
    lag: int


@dataclass(slots=True)
class _Span:
    start: int
    end: int
    # Has no dates of its own, and lies where its subtasks do
    borrowed: bool = False


def _walk(axis: _Axis, start: int, days: int, off: frozenset[int]) -> int:
    """Where work of so many days ends that begins here."""
    if not off:
        return start + days
    at = start
    while days:
        days -= axis.day(at) not in off
        at += 1
    return at


def _walk_back(axis: _Axis, end: int, days: int, off: frozenset[int]) -> int:
    if not off:
        return end - days
    at = end
    while days and at > 0:
        at -= 1
        days -= axis.day(at) not in off
    return at


def _next_free(axis: _Axis, at: int, off: frozenset[int]) -> int:
    while off and axis.day(at) in off:
        at += 1
    return at


def _days_off(away: Mapping[UUID, Iterable[tuple[date, date]]]) -> dict[UUID, frozenset[int]]:
    return {
        who: frozenset(
            day for a, b in times for day in range(a.toordinal(), b.toordinal() + 1)
        )
        for who, times in away.items()
    }  # fmt: skip


def working_days(
    start: date, due: date, calendar: Calendar, away: Iterable[tuple[date, date]] = ()
) -> int:
    """How many days someone works between these two, both included."""
    off = _days_off({UUID(int=0): away})[UUID(int=0)]
    if due.toordinal() - start.toordinal() > _MOST_DAYS:
        raise TooFar
    days = (date.fromordinal(n) for n in range(start.toordinal(), due.toordinal() + 1))
    return sum(calendar.works(d) and d.toordinal() not in off for d in days)


def span(
    start: date, days: int, calendar: Calendar, away: Iterable[tuple[date, date]] = ()
) -> tuple[date, date]:
    """From when to when someone works on what takes so many days, beginning here or later."""
    off = _days_off({UUID(int=0): away})[UUID(int=0)]
    first: date | None = None
    for n in range(start.toordinal(), min(start.toordinal() + _MOST_DAYS, date.max.toordinal())):
        day = date.fromordinal(n)
        if calendar.works(day) and n not in off:
            first = first or day
            days -= 1
            if days <= 0:
                return first, day
    raise TooFar


# How often a plan is worked out again when parents without dates move along with their subtasks
_ROUNDS = 20


def plan(
    items: Sequence[Item],
    links: Sequence[Link],
    calendar: Calendar = Calendar(),
    away: Mapping[UUID, Iterable[tuple[date, date]]] | None = None,
    moves: Mapping[UUID, Dates] | None = None,
) -> Plan:
    """Where every task goes once links and time off are respected. `moves` are wished for: they are
    kept unless a link needs them later, and subtasks move along with their parent."""
    found = _pass(items, links, calendar, away, moves)
    holds = {k.before for k in links if k.kind[0] == "S"}
    if not found.changed or not any(i.id in holds and not (i.start or i.due) for i in items):
        return found
    # A parent without dates begins where its first subtask does, and that is known only once they
    # have moved. What waits for its start then has to look again
    known = {i.id: i for i in items}
    changed = dict(found.changed)
    for _ in range(_ROUNDS):
        now = [
            replace(
                i, start=changed[i.id][0], due=changed[i.id][1],
                days=None if moves and i.id in moves else i.days,
            )
            if i.id in changed
            else i
            for i in items
        ]  # fmt: skip
        found = _pass(now, links, calendar, away, None)
        if not found.changed:
            break
        changed |= found.changed
    return replace(found, changed={t: d for t, d in changed.items() if d != _dates(known[t])})


def _pass(
    items: Sequence[Item],
    links: Sequence[Link],
    calendar: Calendar,
    away: Mapping[UUID, Iterable[tuple[date, date]]] | None,
    moves: Mapping[UUID, Dates] | None,
) -> Plan:
    moves = moves or {}
    known = {i.id: i for i in items}
    wished = {
        i.id: replace(i, start=moves[i.id][0], due=moves[i.id][1], days=None)
        if i.id in moves
        else i
        for i in items
    }
    ordinals = [
        d.toordinal()
        for source in (known, wished)
        for i in source.values()
        for d in (i.start, i.due)
        if d
    ]
    if not ordinals:
        return Plan({}, {}, set(), None)
    axis = _Axis(calendar, min(ordinals), max(ordinals))
    off = _days_off(away or {})
    children: dict[UUID, list[UUID]] = defaultdict(list)
    for i in items:
        if i.parent in known:
            children[i.parent].append(i.id)

    def place(i: Item) -> _Span | None:
        first, last = i.start or i.due, i.due or i.start
        if first is None or last is None or i.state == "cancelled":
            return None
        end = axis.at(last.toordinal() + 1)
        return _Span(end if i.milestone else min(axis.at(first.toordinal()), end), end)

    def days_of(i: Item, at: _Span) -> int:
        if i.days is not None:
            return max(1, i.days)
        mine = off.get(i.owner, frozenset()) if i.owner else frozenset()
        return max(1, sum(axis.day(n) not in mine for n in range(at.start, at.end)))

    spans: dict[UUID, _Span] = {}
    length: dict[UUID, int] = {}

    def settle(task: UUID, shift: int) -> None:
        """Place a task and those under it. `shift` is how far its parent was moved by hand."""
        i, before = wished[task], place(known[task])
        at = place(i)
        if at and before and task in moves:
            shift = at.start - before.start
        elif at and shift and i.state == "open":
            days = days_of(i, at)
            length[task] = days
            if children[task]:
                at = _Span(at.start + shift, at.end + shift)
            elif i.milestone:
                at = _Span(at.end + shift, at.end + shift)
            else:
                mine = off.get(i.owner, frozenset()) if i.owner else frozenset()
                start = _next_free(axis, max(0, at.start + shift), mine)
                at = _Span(start, _walk(axis, start, days, mine))
        for child in children[task]:
            settle(child, shift)
        if at is None and i.state != "cancelled":
            under = [spans[c] for c in children[task] if c in spans]
            if under:
                at = _Span(min(s.start for s in under), max(s.end for s in under), borrowed=True)
        if at:
            spans[task] = at
            if task not in length:
                length[task] = days_of(i, at)

    for i in items:
        if i.parent not in known:
            settle(i.id, 0)

    nodes: dict[_Key, _Node] = {}
    for task, at in spans.items():
        i = wished[task]
        fixed = i.state != "open"
        for end in (0, 1) if children[task] else (0,):
            nodes[task, end] = _Node(
                task, at.start, at.end, fixed, (at.start, at.end), length[task],
                i.days is not None, i.milestone,
                off.get(i.owner, frozenset()) if i.owner else frozenset(),
            )  # fmt: skip

    edges = [
        e
        for e in _edges(
            {t: children[t] for t in spans},
            links,
            lambda p, c: spans[c].start - spans[p].start if p in spans and c in spans else 0,
        )
        if e.source in nodes and e.target in nodes
    ]
    out: dict[_Key, list[_Edge]] = defaultdict(list)
    waits = dict.fromkeys(nodes, 0)
    for e in edges:
        out[e.source].append(e)
        waits[e.target] += 1

    order: list[_Key] = []
    ready = deque(k for k, n in waits.items() if n == 0)
    while ready:
        key = ready.popleft()
        order.append(key)
        node = nodes[key]
        _push(axis, node, key[1] if children[node.task] else None)
        for e in out[key]:
            at_least = (node.end if e.from_end else node.start) + e.lag
            target = nodes[e.target]
            if e.to_end:
                target.not_done_before = max(at_least, target.not_done_before or at_least)
            else:
                target.not_before = max(at_least, target.not_before or at_least)
            waits[e.target] -= 1
            if waits[e.target] == 0:
                ready.append(e.target)

    done = set(order)
    circular = {n.task for k, n in nodes.items() if k not in done}
    slack = _slack(nodes, out, order, wished)

    changed: dict[UUID, Dates] = {}
    for task, at in spans.items():
        if at.borrowed:
            continue
        i, first, last = wished[task], nodes[task, 0], nodes[task, 1 if children[task] else 0]
        # An end that stays keeps its date, which may lie on a weekend
        own = task in moves or at == place(i)
        starts, ends = i.start, i.due
        if not own or last.end != last.was[1]:
            ends = date.fromordinal(axis.day(last.end - 1))
        idle = first.was[0] == first.was[1] != last.end
        if not own or first.start != first.was[0] or idle:
            starts = ends if i.milestone else date.fromordinal(axis.day(first.start))
        # A date that was left open stays open
        dates = (starts if i.start else None, ends if i.due else None)
        if dates != (known[task].start, known[task].due):
            changed[task] = dates
    for task in moves:
        if task in known and task not in spans and moves[task] != _dates(known[task]):
            changed[task] = moves[task]
    last_end = max((n.end for n in nodes.values() if wished[n.task].state == "open"), default=None)
    ends_on = None if last_end is None else date.fromordinal(axis.day(last_end - 1))
    return Plan(changed, slack, circular, ends_on)


def _dates(i: Item) -> Dates:
    return (i.start, i.due)


def _edges(
    children: Mapping[UUID, Collection[UUID]],
    links: Iterable[Link],
    offset: Callable[[UUID, UUID], int],
) -> Iterable[_Edge]:
    """What holds what back. A parent has two ends: its start carries its subtasks along, and they
    stretch its end."""

    def end_of(task: UUID) -> _Key:
        return (task, 1 if children.get(task) else 0)

    for link in links:
        yield _Edge(
            end_of(link.before) if link.kind[0] == "F" else (link.before, 0),
            end_of(link.after) if link.kind[1] == "F" else (link.after, 0),
            link.kind[0] == "F",
            link.kind[1] == "F",
            link.lag,
        )
    for parent, under in children.items():
        if not under:
            continue
        yield _Edge((parent, 0), (parent, 1), from_end=False, to_end=False, lag=0)
        for child in under:
            yield _Edge(
                (parent, 0), (child, 0), from_end=False, to_end=False, lag=offset(parent, child)
            )
            yield _Edge(end_of(child), (parent, 1), from_end=True, to_end=True, lag=0)


def _push(axis: _Axis, n: _Node, side: int | None) -> None:
    """Move one as late as what it waits for asks. `side` is which end of a parent this is."""
    if n.fixed:
        return
    start = max(n.start, n.not_before if n.not_before is not None else n.start)
    until = n.not_done_before
    if side == 0:
        n.start = start
        n.end = n.was[1] + start - n.was[0]
        return
    if side == 1:
        n.end = max(n.was[1] + start - n.was[0], until if until is not None else 0)
        n.start = start
        return
    if n.milestone:
        n.start = n.end = max(start, until if until is not None else start)
        return
    if start > n.start:
        start = _next_free(axis, start, n.off)
    # Somebody chose where it lies now. It only becomes longer if it is known to need more days, and
    # not if all of it lies outside working days
    chosen = start == n.start and (not n.days_known or n.start == n.end)
    end = n.end if chosen else max(n.end, _walk(axis, start, n.days, n.off))
    if until is not None and end < until:
        end = until
        while axis.day(end - 1) in n.off:
            end += 1
        start = max(start, _walk_back(axis, end, n.days, n.off))
    n.start, n.end = start, end


def _end_once_moved(n: _Node) -> int:
    """Work planned wholly outside working days takes its time as soon as it slips."""
    return n.start + n.days if n.start == n.end and not n.milestone else n.end


def _slack(
    nodes: Mapping[_Key, _Node],
    out: Mapping[_Key, Sequence[_Edge]],
    order: Sequence[_Key],
    items: Mapping[UUID, Item],
) -> dict[UUID, int]:
    """How far each can slip before the end of the plan does. Somebody's time off is counted as it
    falls now, so a task that slips past it may have a day or two less than this says. Work wholly
    outside working days may have a day more, if the end of another holds back its end."""
    ends = [n.end for n in nodes.values() if items[n.task].state == "open"]
    if not ends:
        return {}
    last, by_node, found = max(ends), dict[_Key, int](), dict[UUID, int]()
    for key in reversed(order):
        node = nodes[key]
        if node.fixed:
            continue
        end = _end_once_moved(node)
        room = last - end
        for e in out[key]:
            target = nodes[e.target]
            if target.fixed or e.target not in by_node:
                continue
            if e.source[0] == e.target[0]:
                # The two ends of a parent
                gap = target.end - node.end
            else:
                gap = (target.end if e.to_end else target.start) - (
                    (end if e.from_end else node.start) + e.lag
                )
            room = min(room, gap + by_node[e.target])
        room = max(0, room)
        by_node[key] = room
        found[node.task] = min(room, found.get(node.task, room))
    return found


def _within(parents: Mapping[UUID, UUID | None], links: Iterable[Link]) -> list[UUID] | None:
    """A task and one that it is part of. Whatever holds one of them back, the other one feels, so
    a gap between them would grow each time the plan is worked out."""
    for link in links:
        for low, high in ((link.before, link.after), (link.after, link.before)):
            up, seen = parents.get(low), set[UUID]()
            while up is not None and up not in seen:
                if up == high:
                    return [low, high]
                seen.add(up)
                up = parents.get(up)
    return None


def circle(parents: Mapping[UUID, UUID | None], links: Collection[Link]) -> list[UUID] | None:
    """Tasks that would wait for each other, in order, if there are any. `parents` has every task
    of the project."""
    if found := _within(parents, links):
        return found
    children: dict[UUID, list[UUID]] = defaultdict(list)
    for task, parent in parents.items():
        if parent in parents:
            children[parent].append(task)  # type: ignore[index]
    follows: dict[_Key, list[_Key]] = defaultdict(list)
    for e in _edges(children, links, lambda _p, _c: 0):
        follows[e.source].append(e.target)
    seen: dict[_Key, bool] = {}  # True while it is on the way that is being followed
    for first in list(follows):
        if first in seen:
            continue
        way, turns = [first], [iter(follows[first])]
        seen[first] = True
        while way:
            step = next(turns[-1], None)
            if step is None:
                seen[way.pop()] = False
                turns.pop()
            elif step not in seen:
                seen[step] = True
                way.append(step)
                turns.append(iter(follows.get(step, ())))
            elif seen[step]:
                round_ = [task for task, _ in way[way.index(step) :]]
                return list(dict.fromkeys(round_))
    return None
