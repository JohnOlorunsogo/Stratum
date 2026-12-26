"""Projects and tasks."""

from datetime import date, datetime
from typing import Any, Literal
from uuid import UUID, uuid7

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from core.identity.public import MEMBER_ENDED
from core.kit import audit, events
from core.kit.authz import Authz, Grant
from core.kit.db import Module, Tx
from core.kit.errors import Problem
from core.kit.events import Envelope, EventData, Reader
from core.kit.rank import after_last

Visibility = Literal["private", "organization"]
Category = Literal["backlog", "ready", "active", "done", "cancelled"]

PROJECT_CREATED = events.define("work.project.created", "work.events", EventData)
MEMBERS_CHANGED = events.define("work.project.members_changed", "work.events", EventData)
TASK_CREATED = events.define("work.task.created", "work.events", EventData)
TASK_CHANGED = events.define("work.task.changed", "work.events", EventData)

DEFAULT_WORKFLOW: tuple[tuple[str, Category], ...] = (
    ("Backlog", "backlog"),
    ("Ready", "ready"),
    ("In progress", "active"),
    ("Done", "done"),
    ("Cancelled", "cancelled"),
)


class Project(BaseModel):
    id: UUID
    code: str
    name: str
    visibility: Visibility
    version: int


class Status(BaseModel):
    id: UUID
    name: str
    category: Category


class ProjectDetail(Project):
    statuses: list[Status]


class Task(BaseModel):
    id: UUID
    project_id: UUID
    number: int
    title: str
    status_id: UUID
    priority: int
    owner_id: UUID | None
    start_on: date | None
    due_on: date | None
    estimate_secs: int | None
    rank: str
    created_by: UUID
    completed_at: datetime | None
    version: int


_PROJECT = "id, code, name, visibility, version"
_TASK = ", ".join(Task.model_fields)


def _org(tx: Tx) -> UUID:
    assert tx.org_id is not None  # noqa: S101
    return tx.org_id


# --- projects ---------------------------------------------------------------


async def create_project(
    tx: Tx, authz: Authz, *, name: str, code: str, visibility: Visibility, lead: UUID
) -> ProjectDetail:
    org, project_id = _org(tx), uuid7()
    try:
        await tx.conn.execute(
            text(
                "INSERT INTO work.project (org_id, id, code, name, visibility, created_by)"
                " VALUES (:org, :id, :code, :name, :visibility, :by)"
            ),
            {
                "org": org,
                "id": project_id,
                "code": code,
                "name": name,
                "visibility": visibility,
                "by": tx.user_id,
            },
        )
    except IntegrityError as e:
        if "project_org_id_code_key" in str(e.orig):
            raise Problem(409, "code_taken", "Another project uses this code") from e
        raise
    await tx.conn.execute(
        text(
            "INSERT INTO work.workflow_status (org_id, project_id, name, category, position)"
            " VALUES (:org, :project, :name, :category, :position)"
        ),
        [
            {"org": org, "project": project_id, "name": n, "category": c, "position": i}
            for i, (n, c) in enumerate(DEFAULT_WORKFLOW)
        ],
    )
    await tx.conn.execute(
        text(
            "INSERT INTO work.project_member"
            " (org_id, project_id, principal_kind, principal_id, role)"
            " VALUES (:org, :project, 'user', :lead, 'lead')"
        ),
        {"org": org, "project": project_id, "lead": lead},
    )
    await events.emit(
        tx, PROJECT_CREATED, subject=project_id, key=project_id, data=EventData(version=1)
    )
    await _sync_after_commit(tx, authz, project_id)
    found = await get_project(tx, project_id)
    assert found is not None  # noqa: S101
    return found


async def add_project_member(
    tx: Tx, authz: Authz, *, project_id: UUID, user_id: UUID, role: str
) -> None:
    await tx.conn.execute(
        text(
            "INSERT INTO work.project_member"
            " (org_id, project_id, principal_kind, principal_id, role)"
            " VALUES (:org, :project, 'user', :user, :role)"
            " ON CONFLICT (org_id, project_id, principal_kind, principal_id)"
            " DO UPDATE SET role = excluded.role"
        ),
        {"org": _org(tx), "project": project_id, "user": user_id, "role": role},
    )
    await _members_changed(tx, project_id, person=str(user_id), role=role)
    await _sync_after_commit(tx, authz, project_id)


async def _members_changed(tx: Tx, project_id: UUID, **facts: str) -> None:
    version: int = await tx.value(
        "UPDATE work.project SET version = version + 1 WHERE id = :id RETURNING version",
        id=project_id,
    )
    await events.emit(
        tx, MEMBERS_CHANGED, subject=project_id, key=project_id, data=EventData(version=version)
    )
    await audit.record(tx, "project.members_changed", target=project_id, kind="project", **facts)


async def get_project(tx: Tx, project_id: UUID) -> ProjectDetail | None:
    row = (
        await tx.conn.execute(
            text(f"SELECT {_PROJECT} FROM work.project WHERE id = :id AND deleted_at IS NULL"),  # noqa: S608
            {"id": project_id},
        )
    ).one_or_none()
    if row is None:
        return None
    statuses = await tx.conn.execute(
        text(
            "SELECT id, name, category FROM work.workflow_status"
            " WHERE project_id = :id ORDER BY position"
        ),
        {"id": project_id},
    )
    return ProjectDetail(
        **row._mapping, statuses=[Status.model_validate(s, from_attributes=True) for s in statuses]
    )


async def list_projects(
    tx: Tx, visible: list[UUID], *, after: tuple[str, UUID] | None, limit: int
) -> list[Project]:
    rows = await tx.conn.execute(
        text(
            f"SELECT {_PROJECT} FROM work.project"  # noqa: S608
            " WHERE deleted_at IS NULL AND id = ANY(:visible)"
            " AND (CAST(:name AS text) IS NULL OR (name, id) > (:name, CAST(:id AS uuid)))"
            " ORDER BY name, id LIMIT :limit"
        ),
        {
            "visible": visible,
            "name": after[0] if after else None,
            "id": after[1] if after else None,
            "limit": limit,
        },
    )
    return [Project.model_validate(r, from_attributes=True) for r in rows]


async def last_event_number(tx: Tx, project_id: UUID) -> int:
    return (
        await tx.conn.scalar(
            text("SELECT seq FROM events.key_head WHERE org_id = :org AND message_key = :key"),
            {"org": _org(tx), "key": str(project_id)},
        )
        or 0
    )


# --- tasks ------------------------------------------------------------------


async def _check_status(tx: Tx, project_id: UUID, status_id: UUID) -> Category:
    category: Category | None = await tx.conn.scalar(
        text("SELECT category FROM work.workflow_status WHERE project_id = :p AND id = :s"),
        {"p": project_id, "s": status_id},
    )
    if category is None:
        raise Problem(422, "unknown_status", "The project has no such status")
    return category


async def _check_owner(tx: Tx, project_id: UUID, owner_id: UUID) -> None:
    """The accountable owner must be on the project, and a client never owns internal work."""
    if not await tx.conn.scalar(
        text(
            "SELECT true FROM work.project_member WHERE project_id = :p"
            " AND principal_kind = 'user' AND principal_id = :u AND role <> 'client'"
        ),
        {"p": project_id, "u": owner_id},
    ):
        raise Problem(422, "owner_not_on_project", "The owner must be a member of the project")


def _dates(e: IntegrityError) -> Problem | None:
    if "dates_in_order" in str(e.orig):
        return Problem(422, "dates_out_of_order", "The due date is before the start date")
    return None


async def create_task(tx: Tx, project_id: UUID, values: dict[str, Any]) -> Task:
    org = _org(tx)
    # Locks the project row, so numbers, ranks and event order all agree
    number = await tx.conn.scalar(
        text(
            "UPDATE work.project SET next_task_number = next_task_number + 1"
            " WHERE id = :id AND deleted_at IS NULL RETURNING next_task_number - 1"
        ),
        {"id": project_id},
    )
    if number is None:
        raise Problem(404, "not_found", "Not found")
    if values.get("status_id") is None:
        values["status_id"] = await tx.conn.scalar(
            text(
                "SELECT id FROM work.workflow_status WHERE project_id = :p"
                " ORDER BY position LIMIT 1"
            ),
            {"p": project_id},
        )
    category = await _check_status(tx, project_id, values["status_id"])
    if values.get("owner_id") is not None:
        await _check_owner(tx, project_id, values["owner_id"])
    last = await tx.conn.scalar(
        text(
            "SELECT rank FROM work.task WHERE project_id = :p AND deleted_at IS NULL"
            " ORDER BY rank DESC, id DESC LIMIT 1"
        ),
        {"p": project_id},
    )
    try:
        row = (
            await tx.conn.execute(
                text(
                    "INSERT INTO work.task (org_id, project_id, number, title, status_id,"  # noqa: S608
                    " priority, owner_id, start_on, due_on, estimate_secs, rank, created_by,"
                    " completed_at) VALUES (:org, :project, :number, :title, :status_id, :priority,"
                    " :owner_id, :start_on, :due_on, :estimate_secs, :rank, :by,"
                    f" CASE WHEN :done THEN now() END) RETURNING {_TASK}"
                ),
                {
                    **values,
                    "org": org,
                    "project": project_id,
                    "number": number,
                    "rank": after_last(last),
                    "by": tx.user_id,
                    "done": category == "done",
                },
            )
        ).one()
    except IntegrityError as e:
        raise _dates(e) or e from e
    task = Task.model_validate(row, from_attributes=True)
    await events.emit(tx, TASK_CREATED, subject=task.id, key=project_id, data=EventData(version=1))
    return task


async def get_task(tx: Tx, task_id: UUID) -> Task | None:
    row = (
        await tx.conn.execute(
            text(f"SELECT {_TASK} FROM work.task WHERE id = :id AND deleted_at IS NULL"),  # noqa: S608
            {"id": task_id},
        )
    ).one_or_none()
    return Task.model_validate(row, from_attributes=True) if row else None


async def list_tasks(
    tx: Tx, project_id: UUID, *, after: tuple[str, UUID] | None, limit: int
) -> list[Task]:
    rows = await tx.conn.execute(
        text(
            f"SELECT {_TASK} FROM work.task"  # noqa: S608
            " WHERE org_id = :org AND project_id = :p AND deleted_at IS NULL"
            " AND (CAST(:rank AS text) IS NULL"
            '      OR (rank, id) > (CAST(:rank AS text) COLLATE "C", CAST(:id AS uuid)))'
            " ORDER BY rank, id LIMIT :limit"
        ),
        {
            "org": _org(tx),
            "p": project_id,
            "rank": after[0] if after else None,
            "id": after[1] if after else None,
            "limit": limit,
        },
    )
    return [Task.model_validate(r, from_attributes=True) for r in rows]


# Column names come from this list, never from the request
EDITABLE = ("title", "status_id", "priority", "owner_id", "start_on", "due_on", "estimate_secs")


class StaleVersion(Exception):
    def __init__(self, current: Task) -> None:
        self.current = current


async def change_task(tx: Tx, task: Task, version: int, values: dict[str, Any]) -> Task:
    """Raises StaleVersion when someone else changed the task first."""
    changed = [f for f in EDITABLE if f in values and values[f] != getattr(task, f)]
    if task.version != version:
        raise StaleVersion(task)
    if not changed:
        return task
    sets = [f"{f} = :{f}" for f in changed]
    if "status_id" in changed:
        category = await _check_status(tx, task.project_id, values["status_id"])
        sets.append(
            "completed_at = coalesce(completed_at, now())"
            if category == "done"
            else "completed_at = NULL"
        )
    if "owner_id" in changed and values["owner_id"] is not None:
        await _check_owner(tx, task.project_id, values["owner_id"])
    try:
        row = (
            await tx.conn.execute(
                text(
                    f"UPDATE work.task SET {', '.join(sets)}, version = version + 1"  # noqa: S608
                    " WHERE id = :id AND version = :version AND deleted_at IS NULL"
                    f" RETURNING {_TASK}"
                ),
                {**{f: values[f] for f in changed}, "id": task.id, "version": version},
            )
        ).one_or_none()
    except IntegrityError as e:
        raise _dates(e) or e from e
    if row is None:
        # Changed between our read and our write
        current = await get_task(tx, task.id)
        if current is None:
            raise Problem(404, "not_found", "Not found")
        raise StaleVersion(current)
    new = Task.model_validate(row, from_attributes=True)
    await events.emit(
        tx,
        TASK_CHANGED,
        subject=task.id,
        key=task.project_id,
        data=EventData(version=new.version, changed=changed),
    )
    return new


class Leavers(Reader):
    """Leaving the organization ends every project role too. Otherwise someone invited back later
    would quietly have them all again."""

    name = "work.leavers"
    topics = ("identity.events",)
    module = Module.WORK

    async def handle(self, tx: Tx, event: Envelope) -> None:
        if event.type != MEMBER_ENDED.name:
            return
        # Not what they were given after coming back, if this runs late
        for row in await tx.all(
            "DELETE FROM work.project_member WHERE org_id = :org AND principal_kind = 'user'"
            " AND principal_id = :user AND created_at <= CAST(:at AS timestamptz)"
            " RETURNING project_id, role",
            org=_org(tx), user=UUID(event.subject), at=event.time,
        ):  # fmt: skip
            await _members_changed(
                tx, row.project_id, person=event.subject, role_before=row.role, role="none"
            )


# --- grants in the permission engine ----------------------------------------


async def _wanted_grants(tx: Tx, project_id: UUID) -> list[Grant]:
    obj = f"project:{project_id}"
    project = await get_project(tx, project_id)
    if project is None:
        return []
    rows = await tx.conn.execute(
        text(
            "SELECT principal_kind, principal_id, role FROM work.project_member"
            " WHERE project_id = :p"
        ),
        {"p": project_id},
    )
    grants = [
        Grant(
            f"user:{r.principal_id}"
            if r.principal_kind == "user"
            else f"team:{r.principal_id}#member",
            r.role,
            obj,
        )
        for r in rows
    ]
    if project.visibility == "organization":
        grants.append(Grant(f"organization:{tx.org_id}#can_list_people", "open_to_org", obj))
    return grants


async def _sync_after_commit(tx: Tx, authz: Authz, project_id: UUID) -> None:
    """So the person who made the change can act on it at once. The reader below repeats it."""
    wanted = await _wanted_grants(tx, project_id)
    tx.after_commit(lambda: authz.replace_grants(f"project:{project_id}", wanted))


class ProjectGrants(Reader):
    """Keeps the permission engine equal to the project member table."""

    name = "work.project_grants"
    topics = ("work.events",)
    module = Module.WORK
    authz: Authz

    async def handle(self, tx: Tx, event: Envelope) -> None:
        if event.type in (PROJECT_CREATED.name, MEMBERS_CHANGED.name):
            project_id = UUID(event.subject)
            await self.authz.replace_grants(
                f"project:{project_id}", await _wanted_grants(tx, project_id)
            )
