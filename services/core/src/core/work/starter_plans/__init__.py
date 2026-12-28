"""Reads the templates that come with Stratum. Each file here holds those of one field of work.
Its first line names the field, and a template in it reads like this:

    = website: New website
    From kickoff to launch in about eight weeks.
    words: homepage, relaunch
    statuses: Backlog=backlog, In progress=active, Done=done, Cancelled=cancelled
    field: Device = Phone, Desktop
    field: Page: link

    Discover
      kick: Kickoff with the client | Project lead | 1d 3h
        > What to bring, or what done looks like.
      ask: Interview users | Designer | 4d 20h | after kick | !high | #Research | Device = Phone
      agreed: Goals agreed | Project lead | milestone | after ask
      build: Build the pages
        front: Home page | Developer | 9d 60h | after agreed+2, SS ask, FF kick

What stands after `after` has to end first. With SS both may start together, with FF both may end
together, and a number is working days in between. Without statuses it gets the usual ones."""

import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from functools import cache
from importlib.resources import files
from typing import cast, get_args

from pydantic import JsonValue

from core.work.outline import DraftField, DraftLink, DraftTask, key_of
from core.work.projects import DEFAULT_WORKFLOW, Category
from core.work.schedule import Kind


@dataclass
class Plan:
    category: str
    name: str
    description: str = ""
    words: list[str] = field(default_factory=list)
    statuses: list[tuple[str, Category]] = field(default_factory=lambda: list(DEFAULT_WORKFLOW))
    fields: list[DraftField] = field(default_factory=list)
    labels: list[str] = field(default_factory=list)
    # Every role by its key
    roles: dict[str, str] = field(default_factory=dict)
    tasks: list[DraftTask] = field(default_factory=list)
    links: list[DraftLink] = field(default_factory=list)
    # Where a task is, by the short name others wait for it with
    places: dict[str, int] = field(default_factory=dict)


_HEAD = re.compile(r"= ([a-z][a-z0-9-]{1,39}): (.+)")
_TASK = re.compile(r"([a-z][a-z0-9]*): (.+)")
_SIZE = re.compile(r"([1-9]\d*)d(?: ([1-9]\d*)h)?")
_WAIT = re.compile(r"(?:(SS|FF) )?([a-z][a-z0-9]*)([+-]\d+)?")
_PRIORITIES = {"!critical": 0, "!high": 1, "!low": 3}


@cache
def every() -> dict[str, Plan]:
    """By key, in the order of the files."""
    found = dict[str, Plan]()
    texts = (f for f in files(__name__).iterdir() if f.name.endswith(".txt"))
    for file in sorted(texts, key=lambda f: f.name):
        for key, plan in read(file.read_text("utf-8"), file.name):
            if key in found:
                raise ValueError(f"{file.name}: there are two called {key}")
            found[key] = plan
    return found


def read(text: str, name: str) -> Iterator[tuple[str, Plan]]:
    category, *lines = text.splitlines()
    key, plan = "", None
    for number, line in enumerate(lines, 2):
        try:
            if head := _HEAD.fullmatch(line):
                if plan:
                    yield key, _finished(plan)
                key, plan = head[1], Plan(category, head[2])
            elif line.strip():
                if plan is None:
                    raise ValueError("a template begins with =")
                _line(plan, line)
        except (ValueError, KeyError) as e:
            raise ValueError(f"{name}, line {number}: {e}") from e
    if plan:
        yield key, _finished(plan)


def _line(plan: Plan, line: str) -> None:
    said = line.strip()
    level, odd = divmod(len(line) - len(line.lstrip()), 2)
    if odd:
        raise ValueError("indent by two")
    if said.startswith("> "):
        _note(plan, said[2:])
    elif level:
        _task(plan, level, said)
    elif not plan.description:
        plan.description = said
    elif said.startswith("words: "):
        plan.words = said.removeprefix("words: ").split(", ")
    elif said.startswith("statuses: "):
        plan.statuses = [_status(s) for s in said.removeprefix("statuses: ").split(", ")]
    elif said.startswith("field: "):
        plan.fields.append(_field(said.removeprefix("field: ")))
    else:
        plan.tasks.append(_blank(said, None))


def _status(said: str) -> tuple[str, Category]:
    name, _, category = said.partition("=")
    if category not in get_args(Category):
        raise ValueError(f"no such category as {category}")
    return name, cast(Category, category)


def _field(said: str) -> DraftField:
    name, chosen, choices = said.partition(" = ")
    if chosen:
        return DraftField(name=name, kind="choice", currency=None, choices=choices.split(", "))
    name, _, kind = said.partition(": ")
    # Money needs a currency and people belong to one organization, so neither can come along
    if kind not in ("text", "number", "date", "link"):
        raise ValueError(f"no such kind of field as {kind}")
    return DraftField.model_validate({"name": name, "kind": kind, "currency": None, "choices": []})


def _blank(title: str, parent: int | None) -> DraftTask:
    return DraftTask(
        parent=parent, status=0, labels=[], title=title, description=None, priority=2, role=None,
        start=None, due=None, days=None, milestone=False, estimate_secs=None, custom={},
    )  # fmt: skip


def _note(plan: Plan, said: str) -> None:
    part = {"type": "paragraph", "content": [{"type": "text", "text": said}]}
    task = plan.tasks[-1]
    before = task.description["content"] if task.description else []
    task.description = {"type": "doc", "content": [*before, part]}


def _task(plan: Plan, level: int, said: str) -> None:
    here = len(plan.tasks)
    parent = _above(plan, level)
    if not (named := _TASK.fullmatch(said)):
        raise ValueError("a task begins with its short name")
    title, *parts = named[2].split(" | ")
    if named[1] in plan.places:
        raise ValueError(f"there are two called {named[1]}")
    task = _blank(title, parent)
    if parts:
        role, size, *more = parts
        plan.roles.setdefault(key_of(role), role)
        task.role = key_of(role)
        _size(task, size)
        for part in more:
            _more(plan, task, here, part)
        _place(plan, task, here)
    plan.tasks.append(task)
    plan.places[named[1]] = here


def _above(plan: Plan, level: int) -> int:
    """The last one a level higher. Those with work of their own have nothing under them."""
    for at in range(len(plan.tasks) - 1, -1, -1):
        if _level(plan, at) < level:
            if _level(plan, at) != level - 1 or plan.tasks[at].role:
                break
            return at
    raise ValueError("this is not under anything")


def _level(plan: Plan, at: int) -> int:
    parent = plan.tasks[at].parent
    return 0 if parent is None else _level(plan, parent) + 1


def _size(task: DraftTask, said: str) -> None:
    if said == "milestone":
        task.milestone = True
    elif size := _SIZE.fullmatch(said):
        task.days = int(size[1])
        task.estimate_secs = int(size[2]) * 3600 if size[2] else None
    else:
        raise ValueError(f"cannot read how long {said} is")


def _more(plan: Plan, task: DraftTask, here: int, said: str) -> None:
    if said.startswith("after "):
        plan.links += [_link(plan, here, w) for w in said.removeprefix("after ").split(", ")]
        waits = [k.before for k in plan.links if k.after == here]
        if len(set(waits)) < len(waits):
            raise ValueError("two tasks have one link between them")
    elif said.startswith("#"):
        if said[1:] not in plan.labels:
            plan.labels.append(said[1:])
        task.labels.append(plan.labels.index(said[1:]))
    elif said in _PRIORITIES:
        task.priority = _PRIORITIES[said]
    else:
        name, _, value = said.partition(" = ")
        at = next((i for i, f in enumerate(plan.fields) if f.name == name), None)
        if at is None:
            raise ValueError(f"no such field as {name}")
        task.custom[str(at)] = _value(plan.fields[at], value)


def _value(of: DraftField, said: str) -> JsonValue:
    if of.kind == "choice":
        return of.choices.index(said)
    return int(said) if of.kind == "number" else said


def _link(plan: Plan, here: int, said: str) -> DraftLink:
    if not (wait := _WAIT.fullmatch(said)):
        raise ValueError(f"cannot read what {said} waits for")
    kind: Kind = "SS" if wait[1] == "SS" else "FF" if wait[1] == "FF" else "FS"
    return DraftLink(before=plan.places[wait[2]], after=here, kind=kind, lag=int(wait[3] or 0))


def _place(plan: Plan, task: DraftTask, here: int) -> None:
    """As soon as those it waits for allow. Between days, so a task of one day goes from 3 to 4 and
    a milestone at the end of it lies at 4."""
    days = task.days or 0
    start = 0
    for link in plan.links:
        if link.after != here:
            continue
        first, last = _span(plan, link.before)
        at = (first if link.kind == "SS" else last) + link.lag
        start = max(start, at - days if link.kind == "FF" else at)
    # A milestone lies on the day it ends
    task.start = start if days else None
    task.due = start + days - 1 if days else max(0, start - 1)


def _span(plan: Plan, at: int) -> tuple[int, int]:
    task = plan.tasks[at]
    if task.due is not None:
        return (task.start if task.start is not None else task.due + 1), task.due + 1
    spans = [_span(plan, i) for i, t in enumerate(plan.tasks) if t.parent == at]
    return min(s[0] for s in spans), max(s[1] for s in spans)


def _finished(plan: Plan) -> Plan:
    """What has parts lies where they do."""
    above = {t.parent for t in plan.tasks}
    # From the lowest level up
    for at in range(len(plan.tasks) - 1, -1, -1):
        if at in above:
            start, end = _span(plan, at)
            task = plan.tasks[at]
            task.start, task.due, task.days = start, end - 1, end - start
        elif not plan.tasks[at].role:
            raise ValueError(f"{plan.name}: nothing is under {plan.tasks[at].title}")
    return plan
