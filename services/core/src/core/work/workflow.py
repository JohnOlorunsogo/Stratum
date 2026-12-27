"""The statuses of a project, in the order its board shows them. Leads keep the list."""

from collections.abc import Sequence
from uuid import UUID, uuid7

from sqlalchemy.exc import IntegrityError

from core.kit.db import Tx
from core.kit.errors import Problem, not_found
from core.work import touch
from core.work.base import hold, org_of, read
from core.work.history import Changed
from core.work.projects import Category, Status

MOST = 30
ORDER: tuple[Category, ...] = ("backlog", "ready", "active", "done", "cancelled")
OPEN = ORDER[:3]


async def of_project(tx: Tx, project_id: UUID) -> list[Status]:
    rows = await tx.all(
        "SELECT id, name, category FROM work.workflow_status"
        " WHERE org_id = :org AND project_id = :p ORDER BY position",
        org=org_of(tx), p=project_id,
    )  # fmt: skip
    return [read(Status, r) for r in rows]


async def add(tx: Tx, project_id: UUID, name: str, category: Category) -> Status:
    """After the last one of its kind."""
    await hold(tx, project_id)
    now = await of_project(tx, project_id)
    if len(now) >= MOST:
        raise Problem(409, "too_many_statuses", f"A project holds at most {MOST} statuses")
    new = Status(id=uuid7(), name=name, category=category)
    before = [i for i, s in enumerate(now, 1) if ORDER.index(s.category) <= ORDER.index(category)]
    place = max(before, default=0)
    try:
        await tx.run(
            "INSERT INTO work.workflow_status (org_id, id, project_id, name, category, position)"
            " VALUES (:org, :id, :p, :name, :category, :position)",
            org=org_of(tx), id=new.id, p=project_id, name=name, category=category, position=place,
        )  # fmt: skip
    except IntegrityError as e:
        raise _taken(e) or e from e
    await _put_in_order(tx, project_id, [*now[:place], new, *now[place:]])
    await touch.project(tx, project_id, "statuses", Changed("statuses", None, new))
    return new


async def rename(tx: Tx, project_id: UUID, status_id: UUID, name: str) -> Status:
    await hold(tx, project_id)
    now = _one(await of_project(tx, project_id), status_id)
    if now.name == name:
        return now
    try:
        await tx.run(
            "UPDATE work.workflow_status SET name = :name WHERE org_id = :org AND id = :id",
            org=org_of(tx), id=status_id, name=name,
        )  # fmt: skip
    except IntegrityError as e:
        raise _taken(e) or e from e
    new = now.model_copy(update={"name": name})
    await touch.project(tx, project_id, "statuses", Changed("statuses", now, new))
    return new


async def reorder(tx: Tx, project_id: UUID, ids: Sequence[UUID]) -> list[Status]:
    await hold(tx, project_id)
    now = await of_project(tx, project_id)
    known = {s.id: s for s in now}
    if sorted(ids) != sorted(known):
        raise Problem(409, "statuses_changed", "Someone changed the statuses. Look again first")
    new = [known[i] for i in ids]
    if new != now:
        await _put_in_order(tx, project_id, new)
        await touch.project(
            tx, project_id, "statuses",
            Changed("status_order", [s.name for s in now], [s.name for s in new]),
        )  # fmt: skip
    return new


async def remove(tx: Tx, project_id: UUID, status_id: UUID, move_to: UUID | None) -> None:
    """Its tasks go to another status, those in the trash too."""
    # Nobody may put a task into this status meanwhile, so this waits for every other change
    await hold(tx, project_id, "UPDATE")
    now = await of_project(tx, project_id)
    gone = _one(now, status_id)
    left = [s for s in now if s.id != status_id]
    if not any(s.category in OPEN for s in left):
        raise Problem(409, "last_open_status", "A project needs a status for open tasks")
    if not any(s.category == "done" for s in left):
        raise Problem(409, "last_done_status", "A project needs a status for finished tasks")
    ids = {"org": org_of(tx), "p": project_id, "gone": status_id}
    if await tx.value(
        "SELECT true FROM work.task WHERE org_id = :org AND project_id = :p AND status_id = :gone"
        " LIMIT 1", **ids,
    ):  # fmt: skip
        target = next((s for s in left if s.id == move_to), None)
        if target is None:
            raise Problem(422, "tasks_need_a_status", "Choose where the tasks of this status go")
        if target.category == "done" and gone.category != "done" and await tx.value(
            "SELECT true FROM work.task WHERE org_id = :org AND project_id = :p"
            " AND status_id = :gone AND needs_approval AND approval IS DISTINCT FROM 'approved'"
            " LIMIT 1", **ids,
        ):  # fmt: skip
            raise Problem(
                409, "approval_needed", "The client has not approved a milestone in this status yet"
            )
        # In one statement each, because a status can hold thousands of tasks
        await tx.run(
            "INSERT INTO work.change (org_id, project_id, task_id, actor_id, field, before, after)"
            " SELECT org_id, project_id, id, :by, 'status_id', CAST(:old AS jsonb),"
            "        CAST(:new AS jsonb)"
            " FROM work.task WHERE org_id = :org AND project_id = :p AND status_id = :gone",
            **ids, by=tx.user_id, old=gone.model_dump_json(), new=target.model_dump_json(),
        )  # fmt: skip
        await tx.run(
            "UPDATE work.task SET status_id = :target, version = version + 1, completed_at ="
            " CASE WHEN :done THEN coalesce(completed_at, now()) END"
            " WHERE org_id = :org AND project_id = :p AND status_id = :gone",
            **ids, target=target.id, done=target.category == "done",
        )  # fmt: skip
    await tx.run("DELETE FROM work.workflow_status WHERE org_id = :org AND id = :gone"
                 " AND project_id = :p", **ids)  # fmt: skip
    await touch.project(tx, project_id, "statuses", Changed("statuses", gone, None))


async def _put_in_order(tx: Tx, project_id: UUID, statuses: Sequence[Status]) -> None:
    await tx.run(
        "UPDATE work.workflow_status s SET position = o.n"
        " FROM unnest(CAST(:ids AS uuid[])) WITH ORDINALITY o(id, n)"
        " WHERE s.org_id = :org AND s.project_id = :p AND s.id = o.id",
        org=org_of(tx), p=project_id, ids=[s.id for s in statuses],
    )  # fmt: skip


def _one(statuses: Sequence[Status], status_id: UUID) -> Status:
    for s in statuses:
        if s.id == status_id:
            return s
    raise not_found()


def _taken(e: IntegrityError) -> Problem | None:
    if "status_name" in str(e.orig):
        return Problem(409, "status_taken", "The project already has a status with this name")
    return None
