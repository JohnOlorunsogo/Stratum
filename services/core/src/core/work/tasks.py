"""Tasks. Every change goes through `create`, `create_many` or `change`, so none misses its rules or
history."""

import json
from collections.abc import Collection, Mapping, Sequence
from datetime import date, datetime
from itertools import batched
from typing import Any, Literal, NamedTuple
from uuid import UUID

from pydantic import BaseModel, JsonValue
from sqlalchemy.exc import IntegrityError

from core.kit import audit
from core.kit.db import Tx
from core.kit.errors import Problem, not_found
from core.kit.rank import after_last, between
from core.work import calendars, dependencies, history, labels, tell
from core.work import fields as custom_fields
from core.work.base import Stale, archived, columns, hold, org_of, read
from core.work.happenings import TASK_CHANGED, TASK_CREATED
from core.work.history import Changed
from core.work.projects import Status

MAX_LEVELS = 3
Approval = Literal["asked", "approved", "changes_requested"]


class Task(BaseModel):
    id: UUID
    project_id: UUID
    parent_id: UUID | None
    number: int
    title: str
    status_id: UUID
    priority: int
    owner_id: UUID | None
    # People who help. The owner is never among them
    contributor_ids: list[UUID]
    label_ids: list[UUID]
    start_on: date | None
    due_on: date | None
    # A point in time, on its due date. It has no start and no subtasks
    milestone: bool
    estimate_secs: int | None
    # Which role of a template it was planned for, whoever does it now
    role: str | None
    # The series it is part of, if it comes again and again
    repeat_id: UUID | None
    # Values of the project's own fields, by the id of the field. Empty ones are left out
    custom: dict[str, JsonValue]
    rank: str
    # Direct subtasks, leaving out the cancelled ones
    children: int
    children_done: int
    created_by: UUID
    completed_at: datetime | None
    # Clients on the project see its title, its date, how far it is and the note, and nothing else
    client_visible: bool
    client_note: str | None
    waits_for_client: bool
    # A milestone that cannot be done before the client approves it, and what they said last
    needs_approval: bool
    approval: Approval | None
    version: int


class TaskDetail(Task):
    description: dict[str, Any] | None


_OWN = columns(Task, "contributor_ids", "label_ids", "children", "children_done").split(", ")
COLUMNS = ", ".join(
    [
        *(f"t.{c}" for c in _OWN),
        "ARRAY(SELECT c.user_id FROM work.task_contributor c"
        " WHERE c.org_id = t.org_id AND c.task_id = t.id ORDER BY 1) AS contributor_ids",
        "ARRAY(SELECT l.label_id FROM work.task_label l"
        " WHERE l.org_id = t.org_id AND l.task_id = t.id ORDER BY 1) AS label_ids",
        "k.children, k.children_done",
    ]
)
FROM = (
    " FROM work.task t CROSS JOIN LATERAL ("
    "   SELECT count(*) AS children, count(*) FILTER (WHERE s.category = 'done') AS children_done"
    "   FROM work.task c JOIN work.workflow_status s"
    "     ON s.org_id = c.org_id AND s.project_id = c.project_id AND s.id = c.status_id"
    "   WHERE c.org_id = t.org_id AND c.project_id = t.project_id AND c.parent_id = t.id"
    "     AND c.deleted_at IS NULL AND s.category <> 'cancelled') k"
)


async def _status(tx: Tx, project_id: UUID, status_id: UUID) -> Status:
    row = await tx.one(
        "SELECT id, name, category FROM work.workflow_status WHERE project_id = :p AND id = :s",
        p=project_id, s=status_id,
    )  # fmt: skip
    if row is None:
        raise Problem(422, "unknown_status", "The project has no such status")
    return read(Status, row)


def _check_people(
    owner_id: UUID | None, contributors: Collection[UUID], staff: Collection[UUID]
) -> None:
    if owner_id is not None and owner_id not in staff:
        raise Problem(422, "owner_not_on_project", "The owner must be a member of the project")
    if not set(contributors) <= set(staff):
        raise Problem(
            422, "contributor_not_on_project", "Contributors must be members of the project"
        )


async def fits_under(
    tx: Tx, project_id: UUID, parent_id: UUID, moving: UUID | None, height: int = 1
) -> None:
    """Hold the project first: two such changes at once could each be fine and together make a
    circle, or a fourth level. Say the `height` of what is not in the project yet."""
    above = await tx.all(
        "WITH RECURSIVE up AS ("
        "   SELECT id, parent_id, milestone, 1 AS n FROM work.task"
        "   WHERE org_id = :org AND project_id = :p AND id = :id AND deleted_at IS NULL"
        "   UNION ALL SELECT t.id, t.parent_id, t.milestone, n + 1 FROM work.task t"
        "   JOIN up ON t.org_id = :org AND t.id = up.parent_id WHERE n < 10)"
        " SELECT id, milestone FROM up",
        org=org_of(tx), p=project_id, id=parent_id,
    )  # fmt: skip
    if not above:
        raise Problem(422, "unknown_parent", "The project has no such task")
    if any(r.milestone for r in above):
        raise Problem(422, "parent_is_milestone", "A milestone has no subtasks")
    if moving in {r.id for r in above}:
        raise Problem(422, "parent_inside_task", "A task cannot go under itself or its subtasks")
    if moving is not None:
        height = await tx.value(
            "WITH RECURSIVE down AS ("
            "   SELECT id, 1 AS n FROM work.task WHERE org_id = :org AND id = :id"
            "   UNION ALL SELECT t.id, n + 1 FROM work.task t JOIN down"
            "     ON t.org_id = :org AND t.project_id = :p AND t.parent_id = down.id"
            "   WHERE t.deleted_at IS NULL AND n < 10)"
            " SELECT max(n) FROM down",
            org=org_of(tx), p=project_id, id=moving,
        )  # fmt: skip
    if len(above) + height > MAX_LEVELS:
        raise Problem(422, "too_many_levels", f"Tasks go at most {MAX_LEVELS} levels deep")


_LINKS = {
    "contributor_ids": ("work.task_contributor", "user_id"),
    "label_ids": ("work.task_label", "label_id"),
}


async def _link(tx: Tx, project_id: UUID, task_id: UUID, field: str, ids: list[UUID]) -> None:
    table, column = _LINKS[field]
    await tx.run(
        f"DELETE FROM {table} WHERE org_id = :org AND task_id = :t"  # noqa: S608
        f" AND NOT {column} = ANY(:ids)",
        org=org_of(tx), t=task_id, ids=ids,
    )  # fmt: skip
    await tx.run(
        f"INSERT INTO {table} (org_id, project_id, task_id, {column})"
        " SELECT :org, :p, :t, unnest(CAST(:ids AS uuid[])) ON CONFLICT DO NOTHING",
        org=org_of(tx), p=project_id, t=task_id, ids=ids,
    )  # fmt: skip


def _dates(e: IntegrityError) -> Problem | None:
    if "dates_in_order" in str(e.orig):
        return Problem(422, "dates_out_of_order", "The due date is before the start date")
    if "milestone_one_date" in str(e.orig):
        return Problem(422, "milestone_has_start", "A milestone has a single date")
    return None


async def create(
    tx: Tx, project_id: UUID, values: dict[str, Any], staff: Collection[UUID]
) -> TaskDetail:
    """`staff` is everyone who works on the project, from `members.staff_of`."""
    # Locks the project row, so numbers, ranks and event order all agree
    project = await tx.one(
        "UPDATE work.project SET next_task_number = next_task_number + 1"
        " WHERE org_id = :org AND id = :id AND deleted_at IS NULL"
        " RETURNING next_task_number - 1 AS number, archived_at",
        org=org_of(tx), id=project_id,
    )  # fmt: skip
    if project is None:
        raise not_found()
    if project.archived_at:
        raise archived()
    if values.get("status_id") is None:
        values["status_id"] = await tx.value(
            "SELECT id FROM work.workflow_status WHERE org_id = :org AND project_id = :p"
            " AND category IN ('backlog', 'ready', 'active') ORDER BY position LIMIT 1",
            org=org_of(tx), p=project_id,
        )  # fmt: skip
    status = await _status(tx, project_id, values["status_id"])
    owner_id, parent_id = values.get("owner_id"), values.get("parent_id")
    helpers = sorted(set(values.pop("contributor_ids", ())) - {owner_id})
    _check_people(owner_id, helpers, staff)
    used = await labels.pick(tx, project_id, set(values.pop("label_ids", ())))
    custom = {k: v for k, v in _by_id(values.pop("custom", None)).items() if v is not None}
    if custom:
        custom_fields.changes(await custom_fields.of_project(tx, project_id), {}, custom, staff)
    if parent_id is not None:
        await fits_under(tx, project_id, parent_id, None)
    values.setdefault("milestone", False)
    dates = (values.get("start_on"), values.get("due_on"), owner_id)
    (days,) = [None] if values["milestone"] else await calendars.work_days(tx, project_id, [dates])
    # Those in the trash count too: they come back to where they were
    last = await tx.value(
        "SELECT rank FROM work.task WHERE project_id = :p ORDER BY rank DESC, id DESC LIMIT 1",
        p=project_id,
    )
    try:
        task_id: UUID = await tx.value(
            "INSERT INTO work.task (org_id, project_id, parent_id, number, title, description,"
            " status_id, priority, owner_id, start_on, due_on, milestone, work_days,"
            " estimate_secs, custom, rank, created_by, completed_at)"
            " VALUES (:org, :project, :parent_id, :number, :title,"
            " CAST(:description AS jsonb), :status_id, :priority, :owner_id, :start_on, :due_on,"
            " :milestone, :days, :estimate_secs, CAST(:custom AS jsonb), :rank, :by,"
            " CASE WHEN :done THEN now() END) RETURNING id",
            **{**values, "parent_id": parent_id, "description": _json(values.get("description")),
               "custom": json.dumps(custom)},
            org=org_of(tx), project=project_id, number=project.number, rank=after_last(last),
            by=tx.user_id, days=days, done=status.category == "done",
        )  # fmt: skip
    except IntegrityError as e:
        raise _dates(e) or e from e
    await _link(tx, project_id, task_id, "contributor_ids", helpers)
    await _link(tx, project_id, task_id, "label_ids", list(used))
    await tell.tasks(tx, TASK_CREATED, project_id, [(task_id, 1)])
    await history.note(tx, project_id, task_id, [Changed("created")])
    return await _just_saved(tx, task_id)


class Ready(BaseModel):
    """A new task whose values were all checked already."""

    id: UUID
    parent_id: UUID | None
    title: str
    description: dict[str, Any] | None
    status: Status
    priority: int
    owner_id: UUID | None
    contributor_ids: list[UUID]
    label_ids: list[UUID]
    start_on: date | None
    due_on: date | None
    milestone: bool = False
    estimate_secs: int | None
    role: str | None = None
    repeat_id: UUID | None = None
    custom: dict[str, JsonValue]


async def create_many(
    tx: Tx, project_id: UUID, new: Sequence[Ready], *, created_by: UUID | None = None
) -> None:
    """At the end of the project, in this order. Hold the project first, and check every value as
    `create` does: by then nothing here may be wrong. One statement for all, because thousands of
    single ones take minutes."""
    org = org_of(tx)
    first = await tx.value(
        "UPDATE work.project SET next_task_number = next_task_number + :n"
        " WHERE org_id = :org AND id = :p RETURNING next_task_number - :n",
        org=org, p=project_id, n=len(new),
    )  # fmt: skip
    # Those in the trash count too: they come back to where they were
    rank = await tx.value(
        "SELECT rank FROM work.task WHERE project_id = :p ORDER BY rank DESC, id DESC LIMIT 1",
        p=project_id,
    )
    days = await calendars.work_days(
        tx, project_id, [(t.start_on, t.due_on, t.owner_id) for t in new]
    )
    rows = []
    for number, t in enumerate(new, first):
        rank = after_last(rank)
        rows.append(
            t.model_dump(mode="json", exclude={"status", "contributor_ids", "label_ids"})
            | {
                "number": number, "rank": rank, "status_id": str(t.status.id),
                "done": t.status.category == "done",
                "work_days": None if t.milestone else days[number - first],
            }
        )  # fmt: skip
    await tx.run(
        "INSERT INTO work.task (org_id, project_id, created_by, id, parent_id, number, title,"
        " description, status_id, priority, owner_id, start_on, due_on, milestone, work_days,"
        " estimate_secs, role, repeat_id, custom, rank, completed_at)"
        " SELECT :org, :p, :by, n.id, n.parent_id, n.number, n.title, n.description, n.status_id,"
        " n.priority, n.owner_id, n.start_on, n.due_on, n.milestone, n.work_days, n.estimate_secs,"
        " n.role, n.repeat_id, n.custom, n.rank,"
        " CASE WHEN n.done THEN now() END"
        " FROM jsonb_to_recordset(CAST(:rows AS jsonb)) AS n(id uuid, parent_id uuid, number int,"
        "   title text, description jsonb, status_id uuid, priority int, owner_id uuid,"
        "   start_on date, due_on date, milestone boolean, work_days int,"
        "   estimate_secs int, role text, repeat_id uuid, custom jsonb,"
        "   rank text, done boolean)",
        org=org, p=project_id, by=created_by or tx.user_id, rows=json.dumps(rows),
    )  # fmt: skip
    for field, (table, column) in _LINKS.items():
        pairs = [(t.id, i) for t in new for i in getattr(t, field)]
        # In parts, because one statement for all of them could take longer than any may
        for some in batched(pairs, 2_000, strict=False):
            await tx.run(
                f"INSERT INTO {table} (org_id, project_id, task_id, {column})"  # noqa: S608
                " SELECT :org, :p, * FROM unnest(CAST(:tasks AS uuid[]), CAST(:ids AS uuid[]))",
                org=org, p=project_id, tasks=[t for t, _ in some], ids=[i for _, i in some],
            )  # fmt: skip
    await tell.tasks(tx, TASK_CREATED, project_id, [(t.id, 1) for t in new])
    await history.note_all(tx, [(project_id, t.id, Changed("created")) for t in new])


def _by_id(custom: Mapping[UUID, Any] | None) -> dict[str, Any]:
    return {str(k): v for k, v in (custom or {}).items()}


def _json(description: dict[str, Any] | None) -> str | None:
    return None if description is None else json.dumps(description)


async def get(tx: Tx, task_id: UUID) -> TaskDetail | None:
    row = await tx.one(
        f"SELECT {COLUMNS}, t.description{FROM}"
        " WHERE t.org_id = :org AND t.id = :id AND t.deleted_at IS NULL",
        org=org_of(tx), id=task_id,
    )  # fmt: skip
    return read(TaskDetail, row) if row else None


async def finished(tx: Tx, when: Mapping[UUID, datetime]) -> None:
    """Puts back when these were completed, after they became so again."""
    await tx.run(
        "UPDATE work.task t SET completed_at = n.at"
        " FROM unnest(CAST(:ids AS uuid[]), CAST(:at AS timestamptz[])) AS n(id, at)"
        " WHERE t.org_id = :org AND t.id = n.id AND t.completed_at IS NOT NULL",
        org=org_of(tx), ids=list(when), at=list(when.values()),
    )  # fmt: skip


async def _just_saved(tx: Tx, task_id: UUID) -> TaskDetail:
    task = await get(tx, task_id)
    assert task is not None  # noqa: S101
    return task


async def in_project(
    tx: Tx, project_id: UUID, *, after: tuple[str, UUID] | None, limit: int
) -> list[Task]:
    rows = await tx.all(
        f"SELECT {COLUMNS}{FROM}"
        " WHERE t.org_id = :org AND t.project_id = :p AND t.deleted_at IS NULL"
        " AND (CAST(:rank AS text) IS NULL"
        '      OR (t.rank, t.id) > (CAST(:rank AS text) COLLATE "C", CAST(:id AS uuid)))'
        " ORDER BY t.rank, t.id LIMIT :limit",
        org=org_of(tx), p=project_id, limit=limit,
        rank=after[0] if after else None, id=after[1] if after else None,
    )  # fmt: skip
    return [read(Task, r) for r in rows]


# Column names come from this list, never from the request
EDITABLE = (
    "title", "description", "status_id", "priority", "owner_id", "start_on", "due_on",
    "milestone", "estimate_secs", "parent_id", "client_visible", "client_note",
    "waits_for_client", "needs_approval",
)  # fmt: skip


type Beside = tuple[Literal["before", "after"], UUID]


async def _rank_beside(tx: Tx, task: Task, beside: Beside) -> str:
    """Hold the project first: two cards put in one gap at once would get the same rank."""
    side, neighbour = beside
    ids = {"org": org_of(tx), "p": task.project_id, "me": task.id}
    here: str | None = await tx.value(
        "SELECT rank FROM work.task WHERE org_id = :org AND project_id = :p AND id = :id"
        " AND id <> :me AND deleted_at IS NULL",
        **ids, id=neighbour,
    )  # fmt: skip
    if here is None:
        raise Problem(422, "unknown_neighbour", "The task to put it next to is gone")
    way, order = (">", "") if side == "after" else ("<", " DESC")
    # Trashed ones count too: they come back to where they were
    next_to: str | None = await tx.value(
        "SELECT rank FROM work.task WHERE org_id = :org AND project_id = :p AND id <> :me"  # noqa: S608
        f' AND rank {way} CAST(:here AS text) COLLATE "C" ORDER BY rank{order} LIMIT 1',
        **ids, here=here,
    )  # fmt: skip
    return between(here, next_to) if side == "after" else between(next_to, here)


async def change(
    tx: Tx, task: TaskDetail, version: int, values: dict[str, Any], staff: Collection[UUID],
    beside: Beside | None = None,
) -> TaskDetail:  # fmt: skip
    """Raises Stale when someone else changed the task first."""
    if task.version != version:
        raise Stale(task, task.version)
    project_id = task.project_id
    if values.get("milestone") and not task.milestone:
        # The point it ends at is what is left of it
        due = values.get("due_on", task.due_on) or values.get("start_on", task.start_on)
        values = values | {"start_on": None, "due_on": due}
    if values.get("client_visible") is False:
        values = values | {"waits_for_client": False}
    if values.get("milestone") is False:
        values = values | {"needs_approval": False}
    if values.get("waits_for_client") and not values.get("client_visible", task.client_visible):
        raise Problem(422, "not_shared", "Share the task with the client first")
    if values.get("needs_approval") and not values.get("milestone", task.milestone):
        raise Problem(422, "not_a_milestone", "Clients approve milestones and files")
    owner_id = values.get("owner_id", task.owner_id)
    # Someone made owner stops being a helper
    helpers = sorted(set(values.get("contributor_ids", task.contributor_ids)) - {owner_id})
    links = {"contributor_ids": helpers}
    if "label_ids" in values:
        links["label_ids"] = sorted(set(values["label_ids"]))
    links = {f: ids for f, ids in links.items() if ids != getattr(task, f)}
    fields = [f for f in EDITABLE if f in values and values[f] != getattr(task, f)]
    custom = {
        k: v for k, v in _by_id(values.get("custom")).items() if v != task.custom.get(k)
    }  # fmt: skip
    if not fields and not links and not custom and not beside:
        return task

    # These have to agree with other tasks, so they are made one at a time
    ordering = beside or not {"parent_id", "milestone"}.isdisjoint(fields)
    await hold(tx, project_id, "NO KEY UPDATE" if ordering else "KEY SHARE")
    if beside:
        values = values | {"rank": await _rank_beside(tx, task, beside)}
        fields.append("rank")
    # Only who is new must be on the project: others may have left it since
    _check_people(
        owner_id if "owner_id" in fields else None, set(helpers) - set(task.contributor_ids), staff
    )
    sets = [f"{f} = {'CAST(:description AS jsonb)' if f == 'description' else f':{f}'}"
            for f in fields]  # fmt: skip
    seen = {f: (getattr(task, f), values[f]) for f in fields}
    more: list[Changed] = []
    sent: dict[str, Any] = {}
    if custom:
        known_fields = await custom_fields.of_project(tx, project_id)
        more = custom_fields.changes(known_fields, task.custom, custom, staff)
        sets.append("custom = jsonb_strip_nulls(custom || CAST(:custom AS jsonb))")
        sent["custom"] = json.dumps(custom)
    if "contributor_ids" in links:
        seen["contributor_ids"] = (task.contributor_ids, helpers)
    # With names and numbers, because a status, a label or a parent can change or go later
    if "status_id" in fields:
        status = await _status(tx, project_id, values["status_id"])
        sets.append(
            "completed_at = coalesce(completed_at, now())"
            if status.category == "done"
            else "completed_at = NULL"
        )
        seen["status_id"] = (await _status(tx, project_id, task.status_id), status)
    if not {"status_id", "needs_approval"}.isdisjoint(fields):
        waits = values.get("needs_approval", task.needs_approval) and task.approval != "approved"
        if waits and (
            await _status(tx, project_id, values.get("status_id", task.status_id))
        ).category == "done":  # fmt: skip
            raise Problem(409, "approval_needed", "The client has not approved this milestone yet")
    if "parent_id" in fields:
        if values["parent_id"] is not None:
            await fits_under(tx, project_id, values["parent_id"], task.id)
            await dependencies.refuse_circle_under(
                tx, project_id, task.id, values["parent_id"]
            )  # fmt: skip
        seen["parent_id"] = (
            await named(tx, task.parent_id), await named(tx, values["parent_id"])
        )  # fmt: skip
    if "milestone" in fields and values["milestone"] and await tx.value(
        "SELECT true FROM work.task WHERE org_id = :org AND project_id = :p AND parent_id = :id"
        " AND deleted_at IS NULL LIMIT 1",
        org=org_of(tx), p=project_id, id=task.id,
    ):  # fmt: skip
        raise Problem(422, "milestone_with_subtasks", "A task with subtasks is no milestone")
    if not {"start_on", "due_on", "milestone"}.isdisjoint(fields):
        now = {f: values.get(f, getattr(task, f)) for f in ("start_on", "due_on", "milestone")}
        sets.append("work_days = CAST(:work_days AS int)")
        (sent["work_days"],) = (
            [None]
            if now["milestone"]
            else await calendars.work_days(
                tx, project_id, [(now["start_on"], now["due_on"], owner_id)]
            )
        )
    if "label_ids" in links:
        known = await labels.pick(tx, project_id, set(links["label_ids"]) | set(task.label_ids))
        seen["label_ids"] = (
            [known[i] for i in task.label_ids], [known[i] for i in links["label_ids"]]
        )  # fmt: skip
    try:
        saved = await tx.value(
            f"UPDATE work.task SET {', '.join([*sets, 'version = version + 1'])}"  # noqa: S608
            " WHERE org_id = :org AND id = :id AND version = :version AND deleted_at IS NULL"
            " RETURNING true",
            **{f: _json(values[f]) if f == "description" else values[f] for f in fields},
            **sent, org=org_of(tx), id=task.id, version=version,
        )  # fmt: skip
    except IntegrityError as e:
        raise _dates(e) or e from e
    if not saved:
        # Changed between our read and our write
        current = await get(tx, task.id)
        if current is None or current.project_id != project_id:
            raise not_found()
        raise Stale(current, current.version)
    for field, ids in links.items():
        await _link(tx, project_id, task.id, field, ids)
    newly = set(helpers) - {*task.contributor_ids, task.owner_id}
    if "owner_id" in fields and owner_id:
        newly.add(owner_id)
    await tell.tasks(
        tx, TASK_CHANGED, project_id, [(task.id, version + 1)],
        changed=[*fields, *links, *(["custom"] if custom else [])],
        before=[task.owner_id, *task.contributor_ids],
        given_to=newly,
    )  # fmt: skip
    if "client_visible" in fields:
        await audit.record(
            tx, "item.shared" if values["client_visible"] else "item.unshared", target=task.id,
            kind="task", project=str(project_id),
        )  # fmt: skip
    await history.note(
        tx,
        project_id,
        task.id,
        [*(Changed(f, old, new) for f, (old, new) in seen.items()), *more],
    )
    return await _just_saved(tx, task.id)


class Redated(NamedTuple):
    id: UUID
    start_on: date | None
    due_on: date | None
    work_days: int | None


async def redate(tx: Tx, project_id: UUID, new: Sequence[Redated]) -> list[Redated]:
    """Gives many tasks other dates in one go, and returns those they had, in the same order. Hold
    the project against every other change first, and check that the tasks are there."""
    if not new:
        return []
    ids = [t.id for t in new]
    old = {
        r.id: Redated(r.id, r.start_on, r.due_on, r.work_days)
        for r in await tx.all(
            "SELECT id, start_on, due_on, work_days FROM work.task"
            " WHERE org_id = :org AND project_id = :p AND id = ANY(:ids)",
            org=org_of(tx), p=project_id, ids=ids,
        )
    }  # fmt: skip
    try:
        saved = await tx.all(
            "UPDATE work.task t SET start_on = n.start_on, due_on = n.due_on,"
            " work_days = n.work_days, version = version + 1"
            " FROM unnest(CAST(:ids AS uuid[]), CAST(:starts AS date[]), CAST(:dues AS date[]),"
            "   CAST(:days AS int[])) AS n(id, start_on, due_on, work_days)"
            " WHERE t.org_id = :org AND t.project_id = :p AND t.id = n.id RETURNING t.id, version",
            org=org_of(tx), p=project_id, ids=ids, starts=[t.start_on for t in new],
            dues=[t.due_on for t in new], days=[t.work_days for t in new],
        )  # fmt: skip
    except IntegrityError as e:
        raise _dates(e) or e from e
    await tell.tasks(
        tx, TASK_CHANGED, project_id, [(r.id, r.version) for r in saved],
        changed=["start_on", "due_on"],
    )  # fmt: skip
    await history.note_all(
        tx,
        [
            (project_id, t.id, Changed(f, getattr(old[t.id], f), getattr(t, f)))
            for t in new
            for f in ("start_on", "due_on")
            if getattr(old[t.id], f) != getattr(t, f)
        ],
    )
    return [old[t.id] for t in new]


async def named(tx: Tx, task_id: UUID | None) -> dict[str, Any] | None:
    row = await tx.one(
        "SELECT id, number, title FROM work.task WHERE org_id = :org AND id = :id",
        org=org_of(tx), id=task_id,
    )  # fmt: skip
    return dict(row._mapping) if row else None


class Rights(NamedTuple):
    """What someone may do with the tasks of one project."""

    any_task: bool
    own_tasks: bool


# Assigning people, changing dates and what clients see belong to leads and managers
LEAD_FIELDS = frozenset(
    {
        "owner_id", "contributor_ids", "start_on", "due_on", "milestone", "client_visible",
        "client_note", "waits_for_client", "needs_approval",
    }
)  # fmt: skip


def may_change(rights: Rights, person: UUID, task: Task, values: Mapping[str, Any]) -> bool:
    """The one rule for every way to change a task: alone, many at once, or by an import."""
    if rights.any_task:
        return True
    if not rights.own_tasks or not (task.owner_id == person or person in task.contributor_ids):
        return False
    return not any(
        set(values[f] or ()) != set(task.contributor_ids)
        if f == "contributor_ids"
        else values[f] != getattr(task, f)
        for f in LEAD_FIELDS & values.keys()
    )
