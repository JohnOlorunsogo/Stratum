"""Projects: what they are, and which ones a person may see."""

from collections.abc import Collection
from datetime import date, datetime
from typing import Any, Literal
from uuid import UUID, uuid7

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from core.kit import audit, events
from core.kit.authz import Authz
from core.kit.db import Tx
from core.kit.errors import Problem, not_found
from core.kit.events import EventData
from core.work import baselines, fields, grants, history, labels
from core.work.base import Stale, columns, org_of, read
from core.work.fields import CustomField
from core.work.happenings import PROJECT_CHANGED, PROJECT_CREATED
from core.work.history import Changed
from core.work.labels import Label

Visibility = Literal["private", "organization"]
ProjectStatus = Literal["planned", "active", "on_hold", "completed"]
Health = Literal["on_track", "at_risk", "off_track"]
Category = Literal["backlog", "ready", "active", "done", "cancelled"]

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
    client_id: UUID | None
    lead_id: UUID | None
    status: ProjectStatus
    # What the newest status update says
    health: Health | None
    start_on: date | None
    due_on: date | None
    # Its working days. Without one, those of the organization
    calendar_id: UUID | None
    archived_at: datetime | None
    version: int


class Status(BaseModel):
    id: UUID
    name: str
    category: Category


class ProjectDetail(Project):
    description: str
    statuses: list[Status]
    labels: list[Label]
    # What this project adds to its tasks
    fields: list[CustomField]


_PROJECT = columns(Project)


def _refused(e: IntegrityError) -> Problem | None:
    said = str(e.orig)
    if "project_org_id_code_key" in said:
        return Problem(409, "code_taken", "Another project uses this code")
    if "project_dates_in_order" in said:
        return Problem(422, "dates_out_of_order", "The due date is before the start date")
    if "project_client" in said:
        return Problem(422, "unknown_client", "The organization has no such client")
    if "project_calendar" in said:
        return Problem(422, "unknown_calendar", "The organization has no such calendar")
    return None


class Start(BaseModel):
    """What a new project has from the beginning, when it is made from something."""

    workflow: tuple[tuple[str, Category], ...] = DEFAULT_WORKFLOW
    description: str = ""
    start_on: date | None = None
    due_on: date | None = None
    calendar_id: UUID | None = None
    template_version_id: UUID | None = None


async def create(
    tx: Tx, authz: Authz, *, name: str, code: str, visibility: Visibility, lead: UUID,
    client_id: UUID | None = None, start: Start | None = None,
) -> ProjectDetail:  # fmt: skip
    org, project_id, start = org_of(tx), uuid7(), start or Start()
    try:
        await tx.run(
            "INSERT INTO work.project"
            " (org_id, id, code, name, visibility, client_id, lead_id, created_by, description,"
            "  start_on, due_on, calendar_id, template_version_id)"
            " VALUES (:org, :id, :code, :name, :visibility, :client, :lead, :by, :description,"
            "  :start_on, :due_on, :calendar_id, :template_version_id)",
            org=org, id=project_id, code=code, name=name, visibility=visibility,
            client=client_id, lead=lead, by=tx.user_id, **start.model_dump(exclude={"workflow"}),
        )  # fmt: skip
    except IntegrityError as e:
        raise _refused(e) or e from e
    await tx.conn.execute(
        text(
            "INSERT INTO work.workflow_status (org_id, project_id, name, category, position)"
            " VALUES (:org, :project, :name, :category, :position)"
        ),
        [
            {"org": org, "project": project_id, "name": n, "category": c, "position": i}
            for i, (n, c) in enumerate(start.workflow)
        ],
    )
    await tx.run(
        "INSERT INTO work.project_member (org_id, project_id, principal_kind, principal_id, role)"
        " VALUES (:org, :project, 'user', :lead, 'lead')",
        org=org, project=project_id, lead=lead,
    )  # fmt: skip
    await events.emit(
        tx, PROJECT_CREATED, subject=project_id, key=project_id, data=EventData(version=1)
    )
    await history.note(tx, project_id, None, [Changed("created")])
    await grants.sync_after_commit(tx, authz, project_id)
    found = await get(tx, project_id)
    assert found is not None  # noqa: S101
    return found


async def get(tx: Tx, project_id: UUID) -> ProjectDetail | None:
    row = await tx.one(
        f"SELECT {_PROJECT}, description FROM work.project"  # noqa: S608
        " WHERE id = :id AND deleted_at IS NULL",
        id=project_id,
    )
    if row is None:
        return None
    statuses = await tx.all(
        "SELECT id, name, category FROM work.workflow_status"
        " WHERE project_id = :id ORDER BY position",
        id=project_id,
    )
    return ProjectDetail(
        **row._mapping,
        statuses=[read(Status, s) for s in statuses],
        labels=await labels.of_project(tx, project_id),
        fields=await fields.of_project(tx, project_id),
    )


# Column names come from this list, never from the request
EDITABLE = (
    "name", "client_id", "lead_id", "start_on", "due_on", "status", "visibility", "description",
    "calendar_id",
)  # fmt: skip


async def change(
    tx: Tx, authz: Authz, project_id: UUID, version: int, values: dict[str, Any]
) -> ProjectDetail:
    """Call `members.lead` first. Raises Stale when someone else changed the project first."""
    now = await get(tx, project_id)
    if now is None:
        raise not_found()
    if now.version != version:
        raise Stale(now, now.version)
    fields = [f for f in EDITABLE if f in values and values[f] != getattr(now, f)]
    if not fields:
        return now
    if "lead_id" in fields and not await tx.value(
        "SELECT true FROM work.project_member WHERE org_id = :org AND project_id = :p"
        " AND principal_kind = 'user' AND principal_id = :id AND role = 'lead'",
        org=org_of(tx), p=project_id, id=values["lead_id"],
    ):  # fmt: skip
        raise Problem(422, "not_a_lead", "Give this person the Lead role first")
    try:
        await tx.run(
            f"UPDATE work.project SET {', '.join(f'{f} = :{f}' for f in fields)},"  # noqa: S608
            " version = version + 1 WHERE org_id = :org AND id = :id",
            org=org_of(tx), id=project_id, **{f: values[f] for f in fields},
        )  # fmt: skip
    except IntegrityError as e:
        raise _refused(e) or e from e
    await events.emit(
        tx, PROJECT_CHANGED, subject=project_id, key=project_id,
        data=EventData(version=version + 1, changed=fields),
    )  # fmt: skip
    await history.note(
        tx, project_id, None, [Changed(f, getattr(now, f), values[f]) for f in fields]
    )
    if values.get("status") == "active" and "status" in fields:
        await baselines.save(tx, project_id)
    if "visibility" in fields:
        await audit.record(
            tx, "project.visibility_changed", target=project_id, kind="project",
            visibility=values["visibility"],
        )  # fmt: skip
        await grants.sync_after_commit(tx, authz, project_id)
    after = await get(tx, project_id)
    assert after is not None  # noqa: S101
    return after


# A person, their teams, and whether projects open to the organization are open to them.
# The permission engine has the last word on what this finds.
MAY_SEE = (
    "((:open AND p.visibility = 'organization') OR EXISTS ("
    " SELECT FROM work.project_member m WHERE m.org_id = p.org_id AND m.project_id = p.id"
    " AND m.role <> 'client' AND ((m.principal_kind = 'user' AND m.principal_id = :person)"
    "   OR (m.principal_kind = 'team' AND m.principal_id = ANY(:teams)))))"
)


class Wanted(BaseModel):
    """Which projects to list."""

    q: str | None = None
    status: ProjectStatus | None = None
    client_id: UUID | None = None
    # Only those the person is on, alone or in a team
    mine: bool = False
    archived: bool = False


async def candidates(
    tx: Tx, *, wanted: Wanted, teams: Collection[UUID], open_too: bool,
    after: tuple[str, UUID] | None, limit: int,
) -> list[Project]:  # fmt: skip
    """Projects this person seems to have, by name. Ask the permission engine before showing."""
    rows = await tx.all(
        f"SELECT {_PROJECT} FROM work.project p"  # noqa: S608
        f" WHERE p.org_id = :org AND p.deleted_at IS NULL AND {MAY_SEE}"
        " AND (CAST(:name AS text) IS NULL OR (name, id) > (:name, CAST(:id AS uuid)))"
        " AND (CAST(:q AS text) IS NULL OR strpos(lower(name), :q) > 0"
        "      OR strpos(lower(code), :q) = 1)"
        " AND (CAST(:status AS text) IS NULL OR status = :status)"
        " AND (CAST(:client AS uuid) IS NULL OR client_id = :client)"
        " AND (archived_at IS NOT NULL) = :archived"
        " ORDER BY name, id LIMIT :limit",
        org=org_of(tx), archived=wanted.archived, person=tx.user_id, teams=list(teams), limit=limit,
        open=open_too and not wanted.mine, q=wanted.q.lower() if wanted.q else None,
        status=wanted.status, client=wanted.client_id,
        name=after[0] if after else None, id=after[1] if after else None,
    )  # fmt: skip
    return [read(Project, r) for r in rows]


async def last_event_number(tx: Tx, project_id: UUID) -> int:
    return (
        await tx.value(
            "SELECT seq FROM events.key_head WHERE org_id = :org AND message_key = :key",
            org=org_of(tx), key=str(project_id),
        )
        or 0
    )  # fmt: skip
