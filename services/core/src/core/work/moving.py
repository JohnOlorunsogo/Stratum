"""Takes tasks to another project, or copies them. Each project has statuses, labels, fields and
people of its own, so not everything a task has can come along."""

import json
from collections import Counter
from collections.abc import Collection, Iterable, Mapping, Sequence
from typing import Any, NamedTuple
from uuid import UUID

from pydantic import BaseModel

from core.kit.db import Tx
from core.kit.errors import Problem, not_found
from core.kit.rank import after_last
from core.work import dependencies, history, projects, tasks, tell
from core.work import fields as custom_fields
from core.work.base import org_of, read
from core.work.dependencies import Dependency
from core.work.happenings import TASK_CHANGED, TASK_MOVED
from core.work.history import Changed
from core.work.projects import ProjectDetail, Status
from core.work.tasks import TaskDetail

# Subtasks included
MOST = 500


class StatusMatch(BaseModel):
    before: Status
    after: Status


class Lost(BaseModel):
    """Something that cannot come along, and how many tasks have it."""

    name: str
    tasks: int


class LostPerson(BaseModel):
    user_id: UUID
    tasks: int


class Fit(BaseModel):
    """What becomes of tasks in another project."""

    tasks: int
    statuses: list[StatusMatch]
    fields: list[Lost]
    labels: list[Lost]
    owners: list[LostPerson]
    contributors: list[LostPerson]
    # Dependencies on tasks that do not come along
    dependencies: int
    # Tasks that come again. In the other project they no longer do
    repeating: int


async def trees(tx: Tx, project_id: UUID, wanted: Collection[UUID]) -> list[TaskDetail]:
    """These tasks with all their subtasks, each after the one it belongs to, and otherwise in the
    order of the plan."""
    rows = await tx.all(
        "WITH RECURSIVE down AS ("  # noqa: S608
        "   SELECT id FROM work.task"
        "   WHERE org_id = :org AND project_id = :p AND id = ANY(:ids) AND deleted_at IS NULL"
        "   UNION SELECT c.id FROM work.task c JOIN down"
        "     ON c.org_id = :org AND c.project_id = :p AND c.parent_id = down.id"
        "   WHERE c.deleted_at IS NULL)"
        f" SELECT {tasks.COLUMNS}, t.description{tasks.FROM}"
        " WHERE t.org_id = :org AND t.id IN (SELECT id FROM down) ORDER BY t.rank, t.id"
        " LIMIT :most",
        org=org_of(tx), p=project_id, ids=list(wanted), most=MOST + 1,
    )  # fmt: skip
    if len(rows) > MOST:
        raise Problem(
            422, "too_many_tasks", f"With their subtasks these are more than {MOST} tasks"
        )
    found = [read(TaskDetail, r) for r in rows]
    under: dict[UUID | None, list[TaskDetail]] = {}
    ids = {t.id for t in found}
    for t in found:
        under.setdefault(t.parent_id if t.parent_id in ids else None, []).append(t)
    out: list[TaskDetail] = []
    waiting = under.get(None, [])[::-1]
    while waiting:
        out.append(task := waiting.pop())
        waiting += under.get(task.id, [])[::-1]
    return out


class Translation(NamedTuple):
    """How the things of one project are called in another."""

    source: ProjectDetail
    target: ProjectDetail
    staff: Collection[UUID]
    statuses: Mapping[UUID, UUID]
    labels: Mapping[UUID, UUID]
    fields: Mapping[str, str]
    # By field, then by choice
    choices: Mapping[str, Mapping[str, str]]
    # Fields that hold a person
    persons: Collection[str]

    def custom(self, values: Mapping[str, Any]) -> dict[str, Any]:
        out = {}
        for key, value in values.items():
            if key in self.persons and value not in {str(s) for s in self.staff}:
                continue
            if key in self.choices:
                value = self.choices[key].get(value)
            if key in self.fields and value is not None:
                out[self.fields[key]] = value
        return out

    def values(self, task: TaskDetail) -> dict[str, Any]:
        """What the task will be there, apart from its place."""
        return {
            "status_id": self.statuses[task.status_id],
            "owner_id": task.owner_id if task.owner_id in self.staff else None,
            "contributor_ids": [c for c in task.contributor_ids if c in self.staff],
            "label_ids": sorted({self.labels[i] for i in task.label_ids if i in self.labels}),
            "custom": self.custom(task.custom),
        }


async def _project(tx: Tx, project_id: UUID) -> ProjectDetail:
    project = await projects.get(tx, project_id)
    if project is None:
        raise not_found()
    return project


def _same_status(wanted: Status, among: Sequence[Status]) -> Status:
    """The same name, or else the first of its kind."""
    for s in among:
        if s.name.casefold() == wanted.name.casefold():
            return s
    for kinds in ((wanted.category,), ("backlog", "ready", "active")):
        for s in among:
            if s.category in kinds:
                return s
    return among[0]


async def translation(
    tx: Tx, source_id: UUID, target_id: UUID, staff: Collection[UUID],
    chosen: Mapping[UUID, UUID] | None = None,
) -> Translation:  # fmt: skip
    """`staff` works on the target. `chosen` says which status becomes which, where the person did
    not want the obvious one."""
    source = await _project(tx, source_id)
    target = source if source_id == target_id else await _project(tx, target_id)
    statuses = {s.id: _same_status(s, target.statuses).id for s in source.statuses}
    for before, after in (chosen or {}).items():
        if before not in statuses or after not in {s.id for s in target.statuses}:
            raise Problem(422, "unknown_status", "The project has no such status")
        statuses[before] = after
    named = {x.name.casefold(): x.id for x in target.labels}
    own = {(f.name.casefold(), f.kind, f.currency): f for f in target.fields}
    fields: dict[str, str] = {}
    choices: dict[str, dict[str, str]] = {}
    for f in source.fields:
        twin = own.get((f.name.casefold(), f.kind, f.currency))
        if twin is None:
            continue
        fields[str(f.id)] = str(twin.id)
        if f.kind == "choice":
            there = {c.name.casefold(): str(c.id) for c in twin.choices}
            choices[str(f.id)] = {
                str(c.id): there[c.name.casefold()] for c in f.choices if c.name.casefold() in there
            }
    return Translation(
        source=source, target=target, staff=staff, statuses=statuses,
        labels={x.id: named[x.name.casefold()] for x in source.labels
                if x.name.casefold() in named},
        fields=fields, choices=choices,
        persons={str(f.id) for f in source.fields if f.kind == "person"},
    )  # fmt: skip


def _people(found: Iterable[UUID]) -> list[LostPerson]:
    return [LostPerson(user_id=p, tasks=n) for p, n in Counter(found).most_common()]


def fit(going: Sequence[TaskDetail], to: Translation, crossing: int) -> Fit:
    before = {s.id: s for s in to.source.statuses}
    after = {s.id: s for s in to.target.statuses}
    used = {t.status_id for t in going}
    lost_fields, lost_labels = Counter[str](), Counter[str]()
    for t in going:
        kept = to.custom(t.custom)
        lost_fields.update(
            f.name
            for f in to.source.fields
            if str(f.id) in t.custom and to.fields.get(str(f.id), "") not in kept
        )
        lost_labels.update(
            x.name for x in to.source.labels if x.id in t.label_ids and x.id not in to.labels
        )
    return Fit(
        tasks=len(going),
        statuses=[
            StatusMatch(before=before[s.id], after=after[to.statuses[s.id]])
            for s in to.source.statuses
            if s.id in used
        ],
        fields=[Lost(name=n, tasks=c) for n, c in lost_fields.items()],
        labels=[Lost(name=n, tasks=c) for n, c in lost_labels.items()],
        owners=_people(t.owner_id for t in going if t.owner_id and t.owner_id not in to.staff),
        contributors=_people(c for t in going for c in t.contributor_ids if c not in to.staff),
        dependencies=crossing,
        repeating=sum(t.repeat_id is not None for t in going),
    )


class Placed(NamedTuple):
    """A task where it was, or where it goes."""

    id: UUID
    parent_id: UUID | None
    number: int
    rank: str
    values: dict[str, Any]


async def relocate(
    tx: Tx, going: Sequence[TaskDetail], source: ProjectDetail, to: ProjectDetail,
    places: Sequence[Placed],
) -> tuple[dict[UUID, UUID], list[Dependency]]:  # fmt: skip
    """Hold both projects first. All in one statement each, because a task and its subtasks can only
    go together. Returns the subtasks that stayed behind in the trash, with what they were part of,
    and the dependencies that had to end."""
    changes = [
        (to.id, t.id, c)
        for t, p in zip(going, places, strict=True)
        for c in _differences(t, p, source, to)
    ]
    ids = [t.id for t in going]
    org = org_of(tx)
    along, cut = await dependencies.take(tx, source.id, ids)
    for table in ("task_label", "task_contributor"):
        await tx.run(
            f"DELETE FROM work.{table} WHERE org_id = :org AND task_id = ANY(:ids)",  # noqa: S608
            org=org, ids=ids,
        )  # fmt: skip
    # Subtasks in the trash stay behind, and stand on their own if they come back
    behind = {
        r.id: r.parent_id
        for r in await tx.all(
            "SELECT id, parent_id FROM work.task WHERE org_id = :org AND project_id = :p"
            " AND parent_id = ANY(:ids) AND deleted_at IS NOT NULL",
            org=org, p=source.id, ids=ids,
        )
    }  # fmt: skip
    await tx.run(
        "UPDATE work.task SET parent_id = NULL WHERE org_id = :org AND id = ANY(:ids)",
        org=org,
        ids=list(behind),
    )
    by_id = {t.id: t for t in going}
    changes += [
        (
            source.id, child,
            Changed("parent_id", {"id": up, "number": by_id[up].number, "title": by_id[up].title}),
        )
        for child, up in behind.items()
    ]  # fmt: skip
    done = {s.id for s in to.statuses if s.category == "done"}
    saved = await tx.all(
        "UPDATE work.task t SET project_id = :to, parent_id = n.parent_id, number = n.number,"
        " rank = n.rank, repeat_id = NULL,"
        # Other clients are there, or none
        " client_visible = false, client_note = NULL, waits_for_client = false,"
        " needs_approval = false, approval = NULL,"
        " status_id = n.status_id, owner_id = n.owner_id, custom = n.custom,"
        " completed_at = CASE WHEN n.done THEN coalesce(t.completed_at, now()) END,"
        " version = version + 1"
        " FROM jsonb_to_recordset(CAST(:rows AS jsonb)) AS n(id uuid, parent_id uuid, number int,"
        "   rank text, status_id uuid, owner_id uuid, custom jsonb, done boolean)"
        " WHERE t.org_id = :org AND t.id = n.id RETURNING t.id, t.version",
        org=org, to=to.id,
        rows=json.dumps(
            [
                {
                    "id": str(p.id), "parent_id": p.parent_id and str(p.parent_id),
                    "number": p.number, "rank": p.rank, "status_id": str(p.values["status_id"]),
                    "owner_id": p.values["owner_id"] and str(p.values["owner_id"]),
                    "custom": p.values["custom"],
                    "done": UUID(str(p.values["status_id"])) in done,
                }
                for p in places
            ]
        ),
    )  # fmt: skip
    for table, column, field in (
        ("task_label", "label_id", "label_ids"),
        ("task_contributor", "user_id", "contributor_ids"),
    ):
        pairs = [(p.id, i) for p in places for i in p.values[field]]
        await tx.run(
            f"INSERT INTO work.{table} (org_id, project_id, task_id, {column})"  # noqa: S608
            " SELECT :org, :to, * FROM unnest(CAST(:tasks AS uuid[]), CAST(:ids AS uuid[]))",
            org=org, to=to.id, tasks=[t for t, _ in pairs], ids=[i for _, i in pairs],
        )  # fmt: skip
    versions = {r.id: r.version for r in saved}
    out = [(t.id, versions[t.id]) for t in going]
    people = {p for t in going for p in (t.owner_id, *t.contributor_ids)}
    # One for each project, because each has a screen of its own to keep right
    await tell.tasks(tx, TASK_MOVED, source.id, out, before=people)
    await tell.tasks(tx, TASK_CHANGED, to.id, out, changed=["project_id"], before=people)
    await history.note_all(tx, changes)
    await dependencies.give(tx, to.id, along)
    return behind, cut


async def gate_again(tx: Tx, project_id: UUID, gates: Mapping[UUID, Sequence[Any]]) -> None:
    """Milestones that came back need the client's approval as they did before, and have what the
    client had said. A question that was open was taken back when they left."""
    had = {i: said if said != "asked" else None for i, (needs, said) in gates.items() if needs}
    said = {i: s for i, (_, s) in gates.items() if s and s != "asked"} | had
    if not said:
        return
    await tx.run(
        "UPDATE work.task t SET needs_approval = n.needs, approval = n.said"
        " FROM unnest(CAST(:ids AS uuid[]), CAST(:needs AS boolean[]), CAST(:said AS text[]))"
        "   AS n(id, needs, said)"
        " WHERE t.org_id = :org AND t.project_id = :p AND t.id = n.id",
        org=org_of(tx), p=project_id, ids=list(said), needs=[i in had for i in said],
        said=list(said.values()),
    )  # fmt: skip
    await history.note_all(
        tx, [(project_id, i, Changed("needs_approval", False, True)) for i in had]
    )


async def move(
    tx: Tx, going: Sequence[TaskDetail], to: Translation
) -> tuple[dict[UUID, UUID], list[Dependency]]:
    """To the end of the other project, with new numbers. Returns what `relocate` does."""
    ids = {"org": org_of(tx), "p": to.target.id}
    first: int = await tx.value(
        "UPDATE work.project SET next_task_number = next_task_number + :n"
        " WHERE org_id = :org AND id = :p RETURNING next_task_number - :n",
        **ids, n=len(going),
    )  # fmt: skip
    # Those in the trash count too: they come back to where they were
    rank: str | None = await tx.value(
        "SELECT rank FROM work.task WHERE org_id = :org AND project_id = :p"
        " ORDER BY rank DESC, id DESC LIMIT 1",
        **ids,
    )
    together = {t.id for t in going}
    places = []
    for number, t in enumerate(going, first):
        rank = after_last(rank)
        parent = t.parent_id if t.parent_id in together else None
        places.append(Placed(t.id, parent, number, rank, to.values(t)))
    return await relocate(tx, going, to.source, to.target, places)


def _differences(
    task: TaskDetail, place: Placed, source: ProjectDetail, to: ProjectDetail
) -> list[Changed]:
    """For the history, by name: the same label has another id in each project. Without the name of
    the other project, because not everyone who reads this may know of it."""
    new = place.values
    out = [
        Changed(
            "project_id",
            {"id": source.id, "code": source.code, "number": task.number},
            {"id": to.id, "code": to.code, "number": place.number},
        )
    ]
    before = next(s for s in source.statuses if s.id == task.status_id)
    after = next(s for s in to.statuses if s.id == new["status_id"])
    if (before.name, before.category) != (after.name, after.category):
        out.append(Changed("status_id", before, after))
    for f in ("owner_id", "contributor_ids"):
        if new[f] != getattr(task, f):
            out.append(Changed(f, getattr(task, f), new[f]))
    for f in ("client_visible", "waits_for_client", "needs_approval"):
        if getattr(task, f):
            out.append(Changed(f, True, False))
    had = [x for x in source.labels if x.id in task.label_ids]
    has = [x for x in to.labels if x.id in new["label_ids"]]
    if [x.name.casefold() for x in had] != [x.name.casefold() for x in has]:
        out.append(Changed("label_ids", had, has))
    was = custom_fields.said(source.fields, task.custom)
    now = custom_fields.said(to.fields, new["custom"])
    for name in {**was, **now}:
        a, b = was.get(name), now.get(name)
        if a is None or b is None or custom_fields.plain(a) != custom_fields.plain(b):
            out.append(
                Changed(
                    "custom", a or {**(b or {}), "value": None}, b or {**(a or {}), "value": None}
                )
            )
    return out
