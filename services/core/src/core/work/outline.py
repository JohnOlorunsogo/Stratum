"""A project without its dates, people and progress: what a template keeps, and what a copy is made
from. Dates become working days counted from the start, owners become roles."""

import json
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from datetime import date
from typing import Any
from uuid import UUID, uuid7

from pydantic import BaseModel, JsonValue

from core.kit.authz import Authz
from core.kit.db import Tx
from core.kit.errors import Problem, not_found
from core.work import calendars, dependencies, fields, labels, members, projects, schedule, tasks
from core.work.base import hold, org_of
from core.work.dependencies import Dependency
from core.work.fields import Kind
from core.work.projects import Category, ProjectDetail, Start, Status, Visibility

MOST_TASKS = 2_000
MOST_ROLES = 50
_LARGEST = 8_000_000


class Role(BaseModel):
    """Work that goes to one person. `key` stays the same as long as the role does."""

    key: str
    # None while it is only known by who does it now
    name: str | None
    user_id: UUID | None
    tasks: int


class Outline(BaseModel):
    """What a person sees before they use it."""

    tasks: int
    # From the first day of work to the last one, in working days. None without dates
    days: int | None
    roles: list[Role]


class DraftField(BaseModel):
    name: str
    kind: Kind
    currency: str | None
    choices: list[str]


class DraftTask(BaseModel):
    # These are places in the lists of the draft
    parent: int | None
    status: int
    labels: list[int]
    title: str
    description: dict[str, Any] | None
    priority: int
    role: str | None
    # In working days from the start of the project. Less than zero is before it
    start: int | None
    due: int | None
    days: int | None
    milestone: bool
    estimate_secs: int | None
    # By the place of the field. A choice is the place of the choice
    custom: dict[str, JsonValue]


class DraftLink(BaseModel):
    before: int
    after: int
    kind: schedule.Kind
    lag: int


class Draft(BaseModel):
    description: str
    calendar_id: UUID | None
    due: int | None
    statuses: list[tuple[str, Category]]
    labels: list[str]
    fields: list[DraftField]
    roles: list[Role]
    # Each after the one it is part of
    tasks: list[DraftTask]
    links: list[DraftLink]

    def outline(self) -> Outline:
        starts = [t.start if t.start is not None else t.due for t in self.tasks]
        ends = [t.due if t.due is not None else t.start for t in self.tasks]
        dated = [n for n in starts if n is not None], [n for n in ends if n is not None]
        return Outline(
            tasks=len(self.tasks), roles=self.roles,
            days=max(dated[1]) - min(dated[0]) + 1 if dated[0] else None,
        )  # fmt: skip


def key_of(role: str) -> str:
    return f"role:{role.casefold()}"


# --- from a project ---------------------------------------------------------


async def of_project(tx: Tx, project_id: UUID) -> Draft:
    """Leaves out cancelled tasks, everything in the trash, and who helps. What is under a cancelled
    task goes to the one above."""
    # Read in several steps, and nothing may be added between them
    await hold(tx, project_id, archived_too=True)
    project = await projects.get(tx, project_id)
    if project is None:
        raise not_found()
    rows = await tx.all(
        f"SELECT {tasks.COLUMNS}, t.work_days, t.description{tasks.FROM}"
        " WHERE t.org_id = :org AND t.project_id = :p AND t.deleted_at IS NULL"
        " ORDER BY t.rank, t.id LIMIT :most",
        org=org_of(tx), p=project_id, most=MOST_TASKS + 1,
    )  # fmt: skip
    if len(rows) > MOST_TASKS:
        raise Problem(
            422, "too_many_tasks",
            f"Projects of more than {MOST_TASKS} tasks cannot be copied or kept as a template",
        )  # fmt: skip
    status = {s.id: i for i, s in enumerate(project.statuses)}
    cancelled = {s.id for s in project.statuses if s.category == "cancelled"}
    above = {r.id: r.parent_id for r in rows}
    left_out = {r.id for r in rows if r.status_id in cancelled}

    def parent_of(task: UUID) -> UUID | None:
        up = above[task]
        while up in left_out:
            up = above[up]
        return up if up in above else None

    under = defaultdict[UUID | None, list[Any]](list)
    for r in rows:
        if r.id not in left_out:
            under[parent_of(r.id)].append(r)
    kept, waiting = list[Any](), under[None][::-1]
    while waiting:
        kept.append(r := waiting.pop())
        waiting += under[r.id][::-1]
    place = {r.id: i for i, r in enumerate(kept)}

    fresh = _where_work_begins(project.statuses)
    ready = [
        i if s.category in ("backlog", "ready") else fresh for i, s in enumerate(project.statuses)
    ]
    calendar = calendars.engine(await calendars.of_project(tx, project_id))
    origin = project.start_on or min(
        (d for r in kept for d in (r.start_on, r.due_on) if d), default=project.due_on
    )
    ruler = schedule.Ruler(calendar, origin) if origin else None
    label = {x.id: i for i, x in enumerate(project.labels)}
    named = {
        str(f.id): (str(i), {str(c.id): j for j, c in enumerate(f.choices)} or None)
        for i, f in enumerate(project.fields)
        # The people of one project are not those of another
        if f.kind != "person"
    }

    def dates(r: Any) -> tuple[int | None, int | None, int | None]:
        if ruler is None or not (r.start_on or r.due_on):
            return None, None, None
        start = ruler.first(r.start_on) if r.start_on else None
        due = ruler.last(r.due_on) if r.due_on else None
        if start is None or due is None:
            return start, due, None
        # By the work, because days off of its owner say nothing about anybody else
        days = r.work_days if r.work_days and not under[r.id] else max(1, due - start + 1)
        return start, start + days - 1, days

    def custom(values: Mapping[str, Any]) -> dict[str, Any]:
        out = {}
        for key, value in values.items():
            if key in named:
                at, choices = named[key]
                out[at] = choices[value] if choices else value
        return out

    try:
        placed = [dates(r) for r in kept]
        due = ruler.last(project.due_on) if ruler and project.due_on else None
    except schedule.TooFar as e:
        raise calendars.too_far() from e
    return Draft(
        description=project.description, calendar_id=project.calendar_id, due=due,
        statuses=[(s.name, s.category) for s in project.statuses],
        labels=[x.name for x in project.labels],
        fields=[
            DraftField(name=f.name, kind=f.kind, currency=f.currency,
                       choices=[c.name for c in f.choices])
            for f in project.fields
        ],
        roles=_roles(kept),
        tasks=[
            DraftTask(
                parent=place[up] if (up := parent_of(r.id)) else None,
                status=ready[status[r.status_id]], labels=[label[i] for i in r.label_ids],
                title=r.title, description=r.description, priority=r.priority, role=_key(r),
                start=start, due=end, days=days, milestone=r.milestone,
                estimate_secs=r.estimate_secs, custom=custom(r.custom),
            )
            for r, (start, end, days) in zip(kept, placed, strict=True)
        ],
        links=[
            DraftLink(before=place[d.before_id], after=place[d.after_id], kind=d.kind,
                      lag=d.lag_days)
            for d in await dependencies.of_project(tx, project_id)
            if d.before_id in place and d.after_id in place
        ],
    )  # fmt: skip


def _where_work_begins(statuses: Sequence[Status]) -> int:
    for kind in ("backlog", "ready", "active"):
        for i, s in enumerate(statuses):
            if s.category == kind:
                return i
    return 0


def _key(task: Any) -> str | None:
    if task.role:
        return key_of(task.role)
    return f"user:{task.owner_id}" if task.owner_id else None


def _roles(rows: Sequence[Any]) -> list[Role]:
    """The one with the most tasks first."""
    counted = Counter(k for r in rows if (k := _key(r)))
    names = {key_of(r.role): r.role for r in rows if r.role}
    owners = defaultdict[str, set[UUID]](set)
    for r in rows:
        if r.owner_id and (k := _key(r)):
            owners[k].add(r.owner_id)
    return [
        Role(
            key=k, name=names.get(k), tasks=n,
            # When several people share a role, none of them is the obvious one
            user_id=next(iter(owners[k])) if len(owners[k]) == 1 else None,
        )
        for k, n in counted.most_common()
    ]  # fmt: skip


def with_roles(draft: Draft, names: Mapping[str, str]) -> Draft:
    """Every role with its name, and nobody in it. Two with one name become one."""
    if missing := [r for r in draft.roles if r.key not in names]:
        raise Problem(
            409, "roles_changed", "Someone else changed who does what. Look again",
            roles=[r.key for r in missing],
        )  # fmt: skip
    new = {r.key: key_of(names[r.key]) for r in draft.roles}
    first = {key_of(names[r.key]): names[r.key] for r in reversed(draft.roles)}
    if len(first) > MOST_ROLES:
        raise Problem(422, "too_many_roles", f"A template has at most {MOST_ROLES} roles")
    counted = Counter[str]()
    for r in draft.roles:
        counted[new[r.key]] += r.tasks
    return draft.model_copy(
        update={
            "roles": [
                Role(key=k, name=first[k], user_id=None, tasks=n) for k, n in counted.most_common()
            ],
            "tasks": [
                t.model_copy(update={"role": new[t.role] if t.role else None}) for t in draft.tasks
            ],
        }
    )


def packed(draft: Draft) -> str:
    said = json.dumps(draft.model_dump(mode="json"), ensure_ascii=False)
    if len(said) > _LARGEST:
        raise Problem(422, "too_much_text", "This project holds too much text for a template")
    return said


# --- to a project -----------------------------------------------------------


async def build(
    tx: Tx, authz: Authz, draft: Draft, *, name: str, code: str, visibility: Visibility,
    lead: UUID, client_id: UUID | None, start_on: date | None, people: Mapping[str, UUID],
    template_version_id: UUID | None = None,
) -> ProjectDetail:  # fmt: skip
    """A new project with everything in the draft. Its tasks lie where their dependencies and the
    days off of their owners allow. Without a start, they have no dates."""
    if set(people) - {r.key for r in draft.roles}:
        raise Problem(422, "unknown_role", "There is no such role")
    found = await calendars.every(tx)
    calendar_id = next((c.id for c in found if c.id == draft.calendar_id), None)
    working = next((c for c in found if c.id == calendar_id), None) or next(
        (c for c in found if c.is_default), None
    )
    ids = [uuid7() for _ in draft.tasks]
    owners = [people.get(t.role) if t.role else None for t in draft.tasks]
    dates, due_on = await _dated(tx, draft, calendars.engine(working), start_on, ids, owners)
    made = await projects.create(
        tx, authz, name=name, code=code, visibility=visibility, lead=lead, client_id=client_id,
        start=Start(
            workflow=tuple(draft.statuses), description=draft.description, start_on=start_on,
            due_on=due_on, calendar_id=calendar_id, template_version_id=template_version_id,
        ),
    )  # fmt: skip
    for f in draft.fields:
        await fields.add(tx, made.id, f.name, f.kind, f.currency, f.choices)
    await labels.create_many(tx, made.id, draft.labels)
    for person in dict.fromkeys(p for p in people.values() if p != lead):
        await members.add(tx, authz, made.id, person, "contributor")
    project = await projects.get(tx, made.id)
    assert project is not None  # noqa: S101
    by_label = {x.name: x.id for x in project.labels}
    named = {r.key: r.name for r in draft.roles}

    def custom(values: Mapping[str, Any]) -> dict[str, Any]:
        out = {}
        for at, value in values.items():
            field = project.fields[int(at)]
            out[str(field.id)] = (
                str(field.choices[value].id) if field.kind == "choice" else value
            )  # fmt: skip
        return out

    await tasks.create_many(
        tx, project.id,
        [
            tasks.Ready(
                id=ids[i], parent_id=None if t.parent is None else ids[t.parent], title=t.title,
                description=t.description, status=project.statuses[t.status], priority=t.priority,
                owner_id=owners[i], contributor_ids=[],
                label_ids=[by_label[draft.labels[n]] for n in t.labels],
                start_on=dates[i][0], due_on=dates[i][1], milestone=t.milestone,
                estimate_secs=t.estimate_secs, role=named[t.role] if t.role else None,
                custom=custom(t.custom),
            )
            for i, t in enumerate(draft.tasks)
        ],
    )  # fmt: skip
    await dependencies.give(
        tx, project.id,
        [
            Dependency(before_id=ids[d.before], after_id=ids[d.after], kind=d.kind, lag_days=d.lag)
            for d in draft.links
        ],
    )  # fmt: skip
    return project


async def _dated(
    tx: Tx, draft: Draft, calendar: schedule.Calendar, start_on: date | None,
    ids: Sequence[UUID], owners: Sequence[UUID | None],
) -> tuple[list[schedule.Dates], date | None]:  # fmt: skip
    if start_on is None:
        return [(None, None)] * len(ids), None
    ruler = schedule.Ruler(calendar, start_on)

    def day(n: int | None) -> date | None:
        return None if n is None else ruler.day(n)

    try:
        items = [
            schedule.Item(
                ids[i], day(t.start), day(t.due), t.days, t.milestone, "open", owners[i],
                None if t.parent is None else ids[t.parent],
            )
            for i, t in enumerate(draft.tasks)
        ]  # fmt: skip
        away = await calendars.away(tx, {o for o in owners if o})
        links = [schedule.Link(ids[d.before], ids[d.after], d.kind, d.lag) for d in draft.links]
        moved = schedule.plan(items, links, calendar, away).changed
        due_on = day(draft.due)
    except schedule.TooFar as e:
        raise calendars.too_far() from e
    # A project that was due before it began, on days that are not worked here
    due_on = max(due_on, start_on) if due_on else None
    return [moved.get(i.id, (i.start, i.due)) for i in items], due_on
