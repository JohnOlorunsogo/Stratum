"""Tasks from a spreadsheet, into projects that exist or new ones.

`plan` reads the whole file and says what would happen. It changes nothing, and the import runs it
once more inside the transaction that saves. So what is saved is what was shown, or nothing is."""

import hashlib
import json
import re
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Literal, NamedTuple
from uuid import UUID, uuid7

from pydantic import BaseModel, field_validator

from core.kit import sheets
from core.kit.authz import Authz
from core.kit.db import Tx
from core.kit.errors import Problem
from core.work import cells, fields, labels, projects, tasks
from core.work.base import hold, org_of
from core.work.cells import Order
from core.work.fields import CustomField, Value
from core.work.projects import DEFAULT_WORKFLOW, Category, ProjectDetail
from core.work.rich_text import safe_link

MOST_ROWS = 5000
MOST_COLUMNS = 100
MOST_PROJECTS = 50
# Of each kind of thing, how many the preview lists
SHOWN = 200
ROWS_SHOWN = 20
LONGEST_LABEL = 50
LONGEST_FIELD = 60

type Target = Literal[
    "title", "project", "description", "status", "priority", "owner", "contributors", "labels",
    "start", "due", "estimate", "key", "parent", "field",
]  # fmt: skip

_HEADS: dict[Target, str] = {
    "title": "title,task,task name,task title,name,summary,subject",
    "project": "project,project name,project code,projects",
    "description": "description,details,notes,task description",
    "status": "status,state,section/column,column,stage",
    "priority": "priority,importance",
    "owner": "owner,owner email,assignee,assignee email,assigned to,responsible",
    "contributors": "contributors,contributor emails,collaborators,followers,helpers",
    "labels": "labels,label,tags,tag",
    "start": "start,start date,starts,begin,begin date",
    "due": "due,due date,deadline,end date,finish,end",
    "estimate": "estimate,estimate hours,estimate (hours),estimated hours,estimated time,hours",
    "key": "number,no,no.,key,issue key,task id",
    "parent": "parent,parent task,part of,parent key,parent id,subtask of",
}
_KNOWN_HEADS = {head: target for target, heads in _HEADS.items() for head in heads.split(",")}

_STATUS_WORDS: dict[Category, str] = {
    "backlog": "backlog,later,idea,ideas,icebox,someday",
    "ready": "ready,to do,todo,to-do,open,new,not started,planned,next",
    "active": "in progress,active,doing,started,wip,ongoing,working on it,in review,review",
    "done": "done,complete,completed,closed,finished,resolved,fixed",
    "cancelled": "cancelled,canceled,won't do,wont do,dropped,rejected,duplicate",
}
_CATEGORY = {word: c for c, words in _STATUS_WORDS.items() for word in words.split(",")}
# Where a word of one kind goes when the project has no status of that kind
_NEXT_BEST: dict[Category, tuple[Category, ...]] = {
    "backlog": ("backlog", "ready", "active"),
    "ready": ("ready", "backlog", "active"),
    "active": ("active", "ready", "backlog"),
    "done": ("done",),
    "cancelled": ("cancelled",),
}
OPEN: tuple[Category, ...] = ("backlog", "ready", "active")


class Column(BaseModel):
    """What a column of the file fills in. `field` is the name of one of the project's own."""

    to: Target | None = None
    field: str | None = None

    @field_validator("field")
    @classmethod
    def _savable(cls, name: str | None) -> str | None:
        if name and ("\0" in name or not name.isprintable()):
            raise ValueError("holds a character that cannot be saved")
        return name


class Wanted(NamedTuple):
    """How to read the file."""

    # One for each column of the file, or None to guess
    columns: Sequence[Column] | None = None
    # Where tasks go that name no project
    project_id: UUID | None = None
    dates: Order | None = None
    # When neither they nor the file say which way round
    usual_dates: Order = "day_first"
    # Words in the file for statuses, and the status each stands for
    statuses: Mapping[str, str] = {}
    leave_people_out: bool = False


# --- what the preview says --------------------------------------------------


class Trouble(BaseModel):
    """Something to put right first. `row` counts as a spreadsheet does, with the heads as 1."""

    row: int | None
    column: str | None
    says: str


class SeenColumn(Column):
    name: str
    samples: list[str]


class Word(BaseModel):
    """A word in the status column that is no status, and what it is taken to mean."""

    word: str
    tasks: int
    means: str | None


class Going(BaseModel):
    """A project that gets tasks. Without an id it will be made."""

    id: UUID | None
    # None for a new project: it gets one when it is saved
    code: str | None
    name: str
    tasks: int
    new_labels: list[str]


class PlannedTask(BaseModel):
    row: int
    title: str
    project: str
    status: str
    priority: int
    owner_id: UUID | None
    start_on: date | None
    due_on: date | None
    estimate_secs: int | None
    labels: list[str]
    parent: str | None


class Preview(BaseModel):
    columns: list[SeenColumn]
    dates: Order
    # Names that a word for a status can stand for
    status_names: list[str]
    words: list[Word]
    troubles: list[Trouble]
    trouble_count: int
    # People the file names who cannot be given tasks there, and how many times
    people_left_out: dict[str, int]
    tasks: int
    projects: list[Going]
    rows: list[PlannedTask]
    # Stands for all of the above. None while something has to be put right
    plan: str | None


class ImportedTasks(BaseModel):
    tasks: int
    projects: list[Going]


# --- the file ---------------------------------------------------------------


class Sheet(NamedTuple):
    heads: list[str]
    rows: list[tuple[int, list[str]]]
    # The file uses a decimal comma, as far as its separator tells
    comma: bool


def read(raw: str) -> Sheet:
    text = raw.replace("\0", "")
    first = text.lstrip("\ufeff\r\n").split("\n", 1)[0]
    separator = max(",;\t", key=first.count)
    lines = sheets.read(text, separator=separator)
    if len(lines) < 2:
        raise Problem(422, "csv_empty", "The file needs a row of column names, then its tasks")
    if len(lines) > MOST_ROWS + 1:
        raise Problem(422, "csv_rows", f"A file holds at most {MOST_ROWS} tasks. Split this one")
    heads = lines[0][1]
    while heads and not heads[-1]:
        heads.pop()
    if len(heads) > MOST_COLUMNS:
        raise Problem(422, "csv_columns", f"A file has at most {MOST_COLUMNS} columns")
    wide = len(heads)
    rows = [
        (n, [sheets.unsafe(c) for c in row[:wide]] + [""] * (wide - len(row)))
        for n, row in lines[1:]
    ]
    names = [h or f"Column {i}" for i, h in enumerate(heads, 1)]
    return Sheet(names, rows, separator == ";")


def _head(text: str) -> str:
    return cells.fold(re.sub(r"\s+", " ", text.replace("_", " ")).strip())


def guess(sheet: Sheet, own: Collection[CustomField]) -> list[Column]:
    """What each column seems to be, by its name. `own` are the fields of the projects at hand."""
    # An export writes the currency of money beside its name
    mine = {_head(n): f.name for f in own for n in (f.name, f"{f.name} ({f.currency})")}
    out, used = [], set[str]()
    for name in sheet.heads:
        column = Column()
        if (target := _KNOWN_HEADS.get(_head(name))) and target not in used:
            column = Column(to=target)
        elif (found := mine.get(_head(name))) and found not in used:
            column = Column(to="field", field=found)
        used.add(column.field or column.to or "")
        out.append(column)
    return out


def project_words(sheet: Sheet, wanted: Wanted) -> set[str]:
    """Names or codes of projects in the file, as they are written."""
    columns = wanted.columns or guess(sheet, ())
    at = next((i for i, c in enumerate(columns) if c.to == "project"), None)
    if at is None or at >= len(sheet.heads):
        return set()
    return {row[at] for _, row in sheet.rows if row[at]}


def people_words(sheet: Sheet) -> set[str]:
    """Everything in the file that looks like an email address."""
    return {
        word for _, row in sheet.rows for cell in row if "@" in cell for word in cells.emails(cell)
    }


# --- the plan ---------------------------------------------------------------


@dataclass(frozen=True)
class Place:
    """A project the person may see, and what they may do there."""

    detail: ProjectDetail
    may_create: bool
    # Whether they may give work to others, and add labels
    leads: bool
    staff: Collection[UUID]


@dataclass(frozen=True)
class Known:
    me: UUID
    places: Mapping[UUID, Place]
    may_create_projects: bool
    # Members of the organization by email
    people: Mapping[str, UUID]
    codes: Collection[str]


class Planned(NamedTuple):
    row: int
    title: str
    description: dict[str, Any] | None
    status: str
    priority: int
    owner_id: UUID | None
    contributor_ids: list[UUID]
    labels: list[str]
    start_on: date | None
    due_on: date | None
    estimate_secs: int | None
    # By the name of the field, in small letters
    custom: dict[str, Value]


@dataclass
class _Target:
    """A project being filled. `at` is None for a new one."""

    at: Place | None
    name: str
    code: str
    statuses: list[tuple[str, Category]]
    fields: dict[str, CustomField]
    labels: dict[str, str]
    new_labels: dict[str, str] = field(default_factory=dict)
    # In the order of the file, and which of them each belongs to
    tasks: list[Planned] = field(default_factory=list)
    parents: dict[int, int] = field(default_factory=dict)

    @property
    def leads(self) -> bool:
        return self.at is None or self.at.leads


class Plan(NamedTuple):
    preview: Preview
    targets: list[_Target]


def code_for(name: str, taken: Collection[str]) -> str:
    flat = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().upper()
    found = re.findall(r"[A-Z0-9]+", flat)
    base = "".join(w[0] for w in found[:4]) if len(found) > 2 else "".join(found)[:4]
    base = base.lstrip("0123456789")
    base = base if len(base) > 1 else "PR"
    out, n = base, 1
    while out in taken:
        n += 1
        out = f"{base}{n}"
    return out


class _Planner:
    def __init__(self, sheet: Sheet, wanted: Wanted, known: Known) -> None:
        self.sheet, self.wanted, self.known = sheet, wanted, known
        self.troubles: list[Trouble] = []
        self.trouble_count = 0
        self.said: set[tuple[str | None, str]] = set()
        self.words: Counter[str] = Counter()
        self.means: dict[str, str | None] = {}
        self.left_out: Counter[str] = Counter()
        self.targets: dict[str, _Target] = {}
        self.taken = set(known.codes)
        given = [f for p in known.places.values() for f in p.detail.fields]
        self.columns = list(wanted.columns or guess(sheet, given))
        if len(self.columns) != len(sheet.heads):
            raise Problem(422, "wrong_columns", "Say what every column of the file is")
        self.at: dict[Target, int] = {}
        self.own: list[tuple[int, str]] = []
        self._place_columns()
        dated = [i for t, i in self.at.items() if t in ("start", "due")]
        dated += [i for i, _ in self.own]
        self.dates: Order = (
            wanted.dates
            or cells.day_order([row[i] for _, row in sheet.rows for i in dated])
            or wanted.usual_dates
        )
        self.meant = {cells.fold(k): v for k, v in wanted.statuses.items()}

    def _place_columns(self) -> None:
        for i, c in enumerate(self.columns):
            if c.to is None:
                continue
            if c.to == "field":
                name = (c.field or self.sheet.heads[i]).strip()[:LONGEST_FIELD]
                if not name:
                    self.whole("A column that becomes a field needs a name")
                if cells.fold(name) in {cells.fold(n) for _, n in self.own}:
                    self.whole(f"Two columns both fill in {name}")
                self.own.append((i, name))
            elif c.to in self.at:
                self.whole(f"Two columns are both the {c.to}")
            else:
                self.at[c.to] = i
        if "title" not in self.at:
            self.whole("Say which column holds the titles")
        if "project" not in self.at and self.wanted.project_id is None:
            self.whole("Choose the project these tasks go to")

    def whole(self, says: str) -> None:
        """About the file, said once."""
        if (None, says) not in self.said:
            self.said.add((None, says))
            self._add(Trouble(row=None, column=None, says=says))

    def trouble(self, row: int, column: Target | int, says: str) -> None:
        i = column if isinstance(column, int) else self.at.get(column)
        name = None if i is None else self.sheet.heads[i]
        self._add(Trouble(row=row, column=name, says=says))

    def _add(self, trouble: Trouble) -> None:
        # A bad file can have a million. More are counted, not kept
        self.trouble_count += 1
        if len(self.troubles) < 5000 or trouble.row is None:
            self.troubles.append(trouble)

    # --- projects

    def target(self, n: int, row: list[str]) -> _Target | None:
        i = self.at.get("project")
        word = row[i] if i is not None else ""
        if not word:
            place = (
                self.known.places.get(self.wanted.project_id) if self.wanted.project_id else None
            )
            if place is None:
                if i is not None:
                    self.trouble(n, "project", "No project is named here")
                return None
            return self._existing(place)
        key = cells.fold(word)
        if f"new {key}" in self.targets:
            return self.targets[f"new {key}"]
        places = self.known.places.values()
        found = [p for p in places if cells.fold(p.detail.code) == key]
        found = found or [p for p in places if cells.fold(p.detail.name) == key]
        if len(found) > 1:
            self.trouble(n, "project", f"You have {len(found)} projects called {word}. Use a code")
            return None
        return self._existing(found[0]) if found else self._new(n, key, word)

    def _existing(self, place: Place) -> _Target | None:
        p = place.detail
        if p.archived_at:
            self.whole(f"{p.name} is archived, so it cannot take tasks")
            return None
        if not place.may_create:
            self.whole(f"Your role in {p.name} does not let you add tasks")
            return None
        key = str(p.id)
        if key not in self.targets:
            self.targets[key] = _Target(
                at=place, name=p.name, code=p.code,
                statuses=[(s.name, s.category) for s in p.statuses],
                fields={cells.fold(f.name): f for f in p.fields},
                labels={cells.fold(x.name): x.name for x in p.labels},
            )  # fmt: skip
        return self.targets[key]

    def _new(self, n: int, key: str, name: str) -> _Target | None:
        if not self.known.may_create_projects:
            self.whole("You cannot create projects, and the file names some that you do not have")
            self.trouble(n, "project", f"You have no project called {name}")
            return None
        if len(name) > 200:
            self.trouble(n, "project", "The name of a project has at most 200 characters")
            return None
        if len(self.targets) >= MOST_PROJECTS:
            self.whole(f"A file goes to at most {MOST_PROJECTS} projects")
            return None
        if len(self.own) > fields.MOST:
            self.whole(f"A project holds at most {fields.MOST} fields of its own")
        code = code_for(name, self.taken)
        self.taken.add(code)
        made = _Target(
            at=None, name=name, code=code, statuses=list(DEFAULT_WORKFLOW), labels={},
            fields={
                cells.fold(f): CustomField(
                    id=uuid7(), name=f, kind="text", currency=None, choices=[], version=1
                )
                for _, f in self.own
            },
        )  # fmt: skip
        self.targets[f"new {key}"] = made
        return made

    # --- cells

    def status(self, to: _Target, word: str) -> str:
        names = {cells.fold(n): n for n, _ in to.statuses}
        if not word:
            return next(n for n, c in to.statuses if c in OPEN)
        key = cells.fold(word)
        if key in names:
            return names[key]
        self.words[word] += 1
        means = names.get(cells.fold(self.meant.get(key, "")))
        if means is None and key not in self.meant and (category := _CATEGORY.get(key)):
            by_kind = {c: n for n, c in reversed(to.statuses)}
            means = next((by_kind[c] for c in _NEXT_BEST[category] if c in by_kind), None)
        if means is None:
            self.whole(f"Say which status “{word[:60]}” stands for")
        self.means[word] = means if word not in self.means else self.means[word] and means
        return means or word

    def person(self, n: int, column: Target | int, to: _Target, email: str) -> UUID | None:
        """Only people already on the project, because a file gives nobody access."""
        staff = to.at.staff if to.at else {self.known.me}
        who = self.known.people.get(email)
        if who is not None and who in staff and (to.leads or who == self.known.me):
            return who
        self.left_out[email] += 1
        if not self.wanted.leave_people_out:
            on = who is not None and who in staff
            self.trouble(
                n, column,
                f"Your role in {to.name} does not let you give work to others"
                if on
                else f"{email[:100]} is not on {to.name}",
            )  # fmt: skip
        return None

    def custom(self, n: int, i: int, to: _Target, own: CustomField, cell: str) -> Value | None:
        comma = self.sheet.comma
        value: Value | None = None
        match own.kind:
            case "text":
                value = cell if len(cell) <= fields.LONGEST else None
                wants = f"at most {fields.LONGEST} characters"
            case "number":
                read = cells.number(cell, comma=comma)
                wants = "a number"
                if read is not None:
                    value = int(read) if read == int(read) else float(read)
            case "money":
                value = cells.minor(cell, own.currency or "", comma=comma)
                wants = f"an amount in {own.currency}"
            case "date":
                on = cells.day(cell, self.dates)
                value, wants = on.isoformat() if on else None, "a date"
            case "person":
                named = cells.emails(cell)
                if len(named) > 1:
                    self.trouble(n, i, f"{own.name} takes one person")
                who = self.person(n, i, to, (named or [""])[0])
                return str(who) if who else None
            case "choice":
                same = [c for c in own.choices if cells.fold(c.name) == cells.fold(cell)]
                value = str(same[0].id) if same else None
                wants = f"one of its choices, not “{cell[:60]}”"
            case "link":
                link = cell if re.match(r"[a-z]+:", cell, re.IGNORECASE) else f"https://{cell}"
                value, wants = link if safe_link(link) else None, "a web address"
        if value is None:
            self.trouble(n, i, f"{own.name} takes {wants}")
        return value

    # --- one row

    def row(self, n: int, row: list[str]) -> None:
        def cell(target: Target) -> str:
            i = self.at.get(target)
            return row[i] if i is not None else ""

        to = self.target(n, row)
        if to is None:
            return
        title = " ".join(cell("title").split())
        if not title:
            self.trouble(n, "title", "This row has no title")
        elif len(title) > 500:
            self.trouble(n, "title", "A title has at most 500 characters")
        about = None
        if text := cell("description"):
            try:
                about = cells.document(text)
            except ValueError as e:
                self.trouble(n, "description", f"The description is too long: {e}")
        priority = cells.priority(cell("priority")) if cell("priority") else 2
        if priority is None:
            self.trouble(n, "priority", "Write critical, high, normal or low")
        dates: dict[Target, date | None] = {}
        for f in ("start", "due"):
            dates[f] = cells.day(cell(f), self.dates) if cell(f) else None
            found = dates[f]
            if cell(f) and found is None:
                self.trouble(n, f, f"“{cell(f)[:60]}” is not a date")
            elif found and not 1970 <= found.year <= 2100:
                self.trouble(n, f, "The year must be between 1970 and 2100")
        starts, ends = dates["start"], dates["due"]
        if starts and ends and ends < starts:
            self.trouble(n, "due", "The due date is before the start date")
        estimate = cells.seconds(cell("estimate")) if cell("estimate") else None
        if cell("estimate") and estimate is None:
            self.trouble(n, "estimate", "Write hours and minutes, like 2h 30m or 1.5")
        owners = cells.emails(cell("owner"))
        if len(owners) > 1:
            self.trouble(n, "owner", "A task has one owner. Others can be contributors")
        owner = self.person(n, "owner", to, owners[0]) if owners else None
        helpers = [
            self.person(n, "contributors", to, e) for e in cells.emails(cell("contributors"))
        ]
        if len(helpers) > 50:
            self.trouble(n, "contributors", "A task has at most 50 contributors")
        custom: dict[str, Value] = {}
        for i, name in self.own:
            if not row[i]:
                continue
            own = to.fields.get(cells.fold(name))
            if own is None:
                self.whole(f"{to.name} has no field called {name}. Add it there first, or leave"
                           " the column out")  # fmt: skip
            elif (value := self.custom(n, i, to, own, row[i])) is not None:
                custom[cells.fold(name)] = value
        to.tasks.append(
            Planned(
                n, title, about, self.status(to, cell("status")), priority or 0, owner,
                sorted({h for h in helpers if h} - {owner}), self._labels(n, to, cell("labels")),
                starts, ends, estimate, custom,
            )
        )  # fmt: skip

    def _labels(self, n: int, to: _Target, cell: str) -> list[str]:
        out = []
        for word in cells.words(cell):
            key = cells.fold(word)
            if key not in to.labels and key not in to.new_labels:
                if not to.leads:
                    self.trouble(n, "labels", f"{to.name} has no label called {word[:60]}")
                    continue
                if len(word) > LONGEST_LABEL:
                    self.trouble(n, "labels", f"A label has at most {LONGEST_LABEL} characters")
                    continue
                to.new_labels[key] = word
                if len(to.labels) + len(to.new_labels) > labels.MOST:
                    self.whole(f"{to.name} would have more than {labels.MOST} labels")
            out.append(key)
        if len(out) > 50:
            self.trouble(n, "labels", "A task has at most 50 labels")
        return out

    # --- subtasks

    def family(self) -> None:
        if "parent" not in self.at:
            return
        by_number = dict(self.sheet.rows)
        key_at, parent_at = self.at.get("key"), self.at["parent"]
        for to in self.targets.values():
            named: dict[str, list[int]] = defaultdict(list)
            keyed: dict[str, list[int]] = defaultdict(list)
            for i, t in enumerate(to.tasks):
                named[cells.fold(t.title)].append(i)
                if key_at is not None and by_number[t.row][key_at]:
                    keyed[cells.fold(by_number[t.row][key_at])].append(i)
            for i, t in enumerate(to.tasks):
                word = by_number[t.row][parent_at]
                if not word:
                    continue
                found = keyed.get(cells.fold(word)) or named.get(cells.fold(word)) or []
                if len(found) == 1:
                    to.parents[i] = found[0]
                elif found:
                    self.trouble(t.row, "parent", f"{len(found)} rows are called “{word[:60]}”")
                else:
                    self.trouble(
                        t.row, "parent", f"No row for {to.name} is called “{word[:60]}”"
                    )  # fmt: skip
            self._levels(to)

    def _levels(self, to: _Target) -> None:
        for i, t in enumerate(to.tasks):
            up, levels = to.parents.get(i), 1
            while up is not None and levels <= tasks.MAX_LEVELS:
                up, levels = to.parents.get(up), levels + 1
            if levels > tasks.MAX_LEVELS:
                self.trouble(
                    t.row, "parent",
                    f"Tasks go at most {tasks.MAX_LEVELS} levels deep, and never in a circle",
                )  # fmt: skip

    # --- all of it

    def run(self) -> Plan:
        if "title" in self.at:
            for n, row in self.sheet.rows:
                self.row(n, row)
            self.family()
        targets = [t for t in self.targets.values() if t.tasks]
        going = [
            Going(
                id=t.at.detail.id if t.at else None, code=t.code if t.at else None, name=t.name,
                tasks=len(t.tasks), new_labels=list(t.new_labels.values()),
            )
            for t in targets
        ]  # fmt: skip
        names = [n for t in targets for n, _ in t.statuses] or [n for n, _ in DEFAULT_WORKFLOW]
        self.troubles.sort(key=lambda t: t.row or 0)
        fine = not self.troubles and bool(targets)
        preview = Preview(
            columns=[
                SeenColumn(name=name, to=c.to, field=c.field, samples=self._samples(i))
                for i, (name, c) in enumerate(zip(self.sheet.heads, self.columns, strict=True))
            ],
            dates=self.dates, status_names=list(dict.fromkeys(names)),
            words=[
                Word(word=w[:200], tasks=n, means=self.means[w])
                for w, n in self.words.most_common(SHOWN)
            ],
            troubles=self.troubles[:SHOWN], trouble_count=self.trouble_count,
            people_left_out=dict(self.left_out.most_common(SHOWN)),
            tasks=sum(g.tasks for g in going), projects=going,
            rows=[
                PlannedTask(
                    row=t.row, title=t.title, project=to.name, status=t.status, priority=t.priority,
                    owner_id=t.owner_id, start_on=t.start_on, due_on=t.due_on,
                    estimate_secs=t.estimate_secs,
                    labels=[to.labels.get(x) or to.new_labels[x] for x in t.labels],
                    parent=to.tasks[to.parents[i]].title if i in to.parents else None,
                )
                for to in targets
                for i, t in enumerate(to.tasks[:ROWS_SHOWN])
            ][:ROWS_SHOWN],
            plan=_print(targets) if fine else None,
        )  # fmt: skip
        return Plan(preview, targets)

    def _samples(self, i: int) -> list[str]:
        found = dict.fromkeys(row[i] for _, row in self.sheet.rows if row[i])
        return [s[:80] for s in list(found)[:3]]


def _print(targets: Sequence[_Target]) -> str:
    """Two plans have the same one only when they would save the same."""
    all_ = [
        [
            str(t.at.detail.id) if t.at else None, t.name, list(t.new_labels),
            [f.name for f in t.fields.values()] if t.at is None else None,
            sorted(t.parents.items()), t.tasks,
        ]
        for t in targets
    ]  # fmt: skip
    return hashlib.sha256(json.dumps(all_, default=str).encode()).hexdigest()


def plan(sheet: Sheet, wanted: Wanted, known: Known) -> Plan:
    return _Planner(sheet, wanted, known).run()


# --- saving -----------------------------------------------------------------


async def matching(tx: Tx, words: Collection[str], project_id: UUID | None) -> list[UUID]:
    """Projects the file could mean. Ask the permission engine before saying so."""
    rows = await tx.all(
        "SELECT id FROM work.project WHERE org_id = :org AND deleted_at IS NULL"
        " AND (id = :id OR lower(name) IN (SELECT lower(w) FROM unnest(CAST(:words AS text[])) w)"
        "   OR lower(code) IN (SELECT lower(w) FROM unnest(CAST(:words AS text[])) w)) LIMIT 1000",
        org=org_of(tx), id=project_id, words=list(words),
    )  # fmt: skip
    return [r.id for r in rows]


async def codes(tx: Tx) -> set[str]:
    rows = await tx.all("SELECT code FROM work.project WHERE org_id = :org", org=org_of(tx))
    return {r.code for r in rows}


async def details(
    tx: Tx, project_ids: Collection[UUID], *, holding: bool
) -> dict[UUID, ProjectDetail]:
    """Those that are still there. When `holding`, they stay as they are until all is saved."""
    out = {}
    for project_id in sorted(project_ids):
        found = await projects.get(tx, project_id)
        if found and holding and not found.archived_at:
            await hold(tx, project_id)
            found = await projects.get(tx, project_id)
        if found:
            out[project_id] = found
    return out


async def save(tx: Tx, authz: Authz, targets: Sequence[_Target]) -> ImportedTasks:
    done = []
    for t in targets:
        if t.at:
            project_id = t.at.detail.id
        else:
            made = await projects.create(
                tx, authz, name=t.name, code=t.code, visibility="private", lead=_me(tx)
            )
            project_id = made.id
            for own in t.fields.values():
                await fields.add(tx, project_id, own.name, own.kind, own.currency, [])
        await labels.create_many(tx, project_id, list(t.new_labels.values()))
        now = await projects.get(tx, project_id)
        assert now is not None  # noqa: S101
        statuses = {s.name: s for s in now.statuses}
        by_label = {cells.fold(x.name): x.id for x in now.labels}
        by_field = {cells.fold(f.name): f.id for f in now.fields}
        ids = [uuid7() for _ in t.tasks]
        await tasks.create_many(
            tx, project_id,
            [
                tasks.Ready(
                    id=ids[i], parent_id=ids[t.parents[i]] if i in t.parents else None,
                    title=p.title, description=p.description, status=statuses[p.status],
                    priority=p.priority, owner_id=p.owner_id, contributor_ids=p.contributor_ids,
                    label_ids=[by_label[x] for x in p.labels], start_on=p.start_on, due_on=p.due_on,
                    estimate_secs=p.estimate_secs,
                    custom={str(by_field[k]): v for k, v in p.custom.items()},
                )
                for i, p in enumerate(t.tasks)
            ],
        )  # fmt: skip
        done.append(
            Going(
                id=project_id, code=t.code, name=t.name, tasks=len(ids),
                new_labels=list(t.new_labels.values()),
            )
        )  # fmt: skip
    return ImportedTasks(tasks=sum(g.tasks for g in done), projects=done)


def _me(tx: Tx) -> UUID:
    assert tx.user_id is not None  # noqa: S101
    return tx.user_id
