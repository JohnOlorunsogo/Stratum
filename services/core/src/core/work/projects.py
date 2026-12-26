"""Projects: what they are, and which ones a person may see."""

from collections.abc import Collection
from typing import Literal
from uuid import UUID, uuid7

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from core.kit import events
from core.kit.authz import Authz
from core.kit.db import Tx
from core.kit.errors import Problem
from core.kit.events import EventData
from core.work import grants, history
from core.work.base import columns, org_of, read
from core.work.happenings import PROJECT_CREATED
from core.work.history import Changed

Visibility = Literal["private", "organization"]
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
    version: int


class Status(BaseModel):
    id: UUID
    name: str
    category: Category


class ProjectDetail(Project):
    statuses: list[Status]


_PROJECT = columns(Project)


async def create(
    tx: Tx, authz: Authz, *, name: str, code: str, visibility: Visibility, lead: UUID
) -> ProjectDetail:
    org, project_id = org_of(tx), uuid7()
    try:
        await tx.run(
            "INSERT INTO work.project (org_id, id, code, name, visibility, created_by)"
            " VALUES (:org, :id, :code, :name, :visibility, :by)",
            org=org, id=project_id, code=code, name=name, visibility=visibility, by=tx.user_id,
        )  # fmt: skip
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
        f"SELECT {_PROJECT} FROM work.project WHERE id = :id AND deleted_at IS NULL",  # noqa: S608
        id=project_id,
    )
    if row is None:
        return None
    statuses = await tx.all(
        "SELECT id, name, category FROM work.workflow_status"
        " WHERE project_id = :id ORDER BY position",
        id=project_id,
    )
    return ProjectDetail(**row._mapping, statuses=[read(Status, s) for s in statuses])


# A person, their teams, and whether projects open to the organization are open to them.
# The permission engine has the last word on what this finds.
MAY_SEE = (
    "((:open AND p.visibility = 'organization') OR EXISTS ("
    " SELECT FROM work.project_member m WHERE m.org_id = p.org_id AND m.project_id = p.id"
    " AND m.role <> 'client' AND ((m.principal_kind = 'user' AND m.principal_id = :person)"
    "   OR (m.principal_kind = 'team' AND m.principal_id = ANY(:teams)))))"
)


async def candidates(
    tx: Tx, *, teams: Collection[UUID], open_too: bool, after: tuple[str, UUID] | None, limit: int
) -> list[Project]:
    """Projects this person seems to have, by name. Ask the permission engine before showing."""
    rows = await tx.all(
        f"SELECT {_PROJECT} FROM work.project p"  # noqa: S608
        f" WHERE p.org_id = :org AND p.deleted_at IS NULL AND {MAY_SEE}"
        " AND (CAST(:name AS text) IS NULL OR (name, id) > (:name, CAST(:id AS uuid)))"
        " ORDER BY name, id LIMIT :limit",
        org=org_of(tx), person=tx.user_id, teams=list(teams), open=open_too, limit=limit,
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
