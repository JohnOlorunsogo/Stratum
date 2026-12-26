import asyncio
from datetime import date, datetime
from typing import Annotated, Self
from uuid import UUID

from fastapi import APIRouter, Query
from pydantic import Field, model_validator

from core.identity.public import InOrg, OrgContext, teams_of
from core.kit.api import Body, Limit, Page, conflict, decode_cursor, encode_cursor
from core.kit.errors import Problem, not_found
from core.kit.runtime import Run, Runtime
from core.work import labels, members, projects, updates
from core.work.base import Repeatable, Stale, Version, work
from core.work.labels import Label
from core.work.projects import (
    Health,
    Project,
    ProjectDetail,
    ProjectStatus,
    Visibility,
    Wanted,
)
from core.work.updates import Update

router = APIRouter()


class NewProject(Body):
    name: str = Field(min_length=1, max_length=200)
    code: str = Field(pattern=r"^[A-Z][A-Z0-9]{1,9}$", description="Prefix for task numbers")
    visibility: Visibility = "private"
    client_id: UUID | None = None


class ProjectChange(Body):
    """Send only the fields to change. A null clears an optional field."""

    name: str = Field(default="", min_length=1, max_length=200)
    client_id: UUID | None = None
    lead_id: UUID | None = None
    start_on: date | None = None
    due_on: date | None = None
    status: ProjectStatus = "active"
    visibility: Visibility = "private"
    description: str = Field(default="", max_length=5000)

    @model_validator(mode="after")
    def _someone_leads(self) -> Self:
        if "lead_id" in self.model_fields_set and self.lead_id is None:
            raise ValueError("lead_id cannot be empty")
        return self


class ProjectView(ProjectDetail):
    """`actions` lists what the caller may do, so screens offer only what will work."""

    actions: list[str]


SCREEN_ACTIONS = ("can_create_task", "can_edit_any_task", "can_edit_own_task", "can_manage")


async def may_create_projects(org: OrgContext, run: Runtime) -> None:
    await run.authz.require_change(
        org.user_id, "can_create_project", f"organization:{org.org_id}", visible="can_list_people"
    )
    if org.role == "member" and not org.members_create_projects:
        raise Problem(403, "administrators_only", "Ask an administrator to create projects")


@router.post("/projects", status_code=201, operation_id="createProject")
async def create_project(body: NewProject, org: InOrg, run: Run, once: Repeatable) -> ProjectDetail:
    await may_create_projects(org, run)
    async with work(run, org) as tx:
        return await once.run(
            tx, body, ProjectDetail,
            lambda: projects.create(
                tx, run.authz, name=body.name, code=body.code, visibility=body.visibility,
                lead=org.user_id, client_id=body.client_id,
            ),
        )  # fmt: skip


async def visible(
    run: Runtime, org: OrgContext, wanted: Wanted, limit: int, cursor: str | None = None
) -> Page[Project]:
    """The projects this person may open, by name."""
    start = decode_cursor(cursor, (str, UUID)) if cursor else None
    after = (start[0], start[1]) if start else None
    teams = await teams_of(run, org.org_id, org.user_id)
    items: list[Project] = []
    while True:
        async with work(run, org) as tx:
            found = await projects.candidates(
                tx, wanted=wanted, teams=teams, open_too=org.role != "guest", after=after,
                limit=limit + 1,
            )  # fmt: skip
        seen = await run.authz.which(
            org.user_id, "can_view_internal", [f"project:{p.id}" for p in found]
        )
        items += [p for p in found if f"project:{p.id}" in seen]
        # The database and the engine nearly always agree, so this ends on the first round
        if len(found) <= limit or len(items) > limit:
            break
        after = (found[-1].name, found[-1].id)
    page = items[:limit]
    more = len(items) > limit
    return Page(items=page, next_cursor=encode_cursor(page[-1].name, page[-1].id) if more else None)


@router.get("/projects", operation_id="listProjects")
async def list_projects(
    org: InOrg, run: Run, limit: Limit = 50, cursor: str | None = None,
    q: Annotated[str | None, Query(max_length=200, description="Part of a name, or a code")] = None,
    status: ProjectStatus | None = None, client_id: UUID | None = None, mine: bool = False,
) -> Page[Project]:  # fmt: skip
    wanted = Wanted(q=q, status=status, client_id=client_id, mine=mine)
    return await visible(run, org, wanted, limit, cursor)


@router.get("/projects/{project_id}", operation_id="getProject")
async def get_project(project_id: UUID, org: InOrg, run: Run) -> ProjectView:
    return await _view(run, org, project_id)


async def _view(run: Runtime, org: OrgContext, project_id: UUID) -> ProjectView:
    await run.authz.require_read(org.user_id, "can_view_internal", f"project:{project_id}")
    async with work(run, org) as tx:
        project = await projects.get(tx, project_id)
    if project is None:
        raise not_found()
    held = await asyncio.gather(
        *(
            run.authz.allowed(org.user_id, a, f"project:{project_id}", change=False)
            for a in SCREEN_ACTIONS
        )
    )
    actions = [a for a, yes in zip(SCREEN_ACTIONS, held, strict=True) if yes]
    return ProjectView(**project.model_dump(), actions=actions)


@router.patch("/projects/{project_id}", operation_id="changeProject")
async def change_project(
    project_id: UUID, body: ProjectChange, org: InOrg, run: Run, version: Version
) -> ProjectView:
    teams = await members.require_lead(run, org, project_id)
    try:
        async with work(run, org) as tx:
            await members.lead(tx, project_id, teams)
            await projects.change(
                tx, run.authz, project_id, version, body.model_dump(exclude_unset=True)
            )
    except Stale as e:
        raise conflict(e.current, e.version) from e
    return await _view(run, org, project_id)


# --- status updates ---------------------------------------------------------


class NewUpdate(Body):
    health: Health
    reason: str = Field(min_length=1, max_length=2000)


@router.get("/projects/{project_id}/updates", operation_id="listProjectUpdates")
async def list_project_updates(
    project_id: UUID, org: InOrg, run: Run, limit: Limit = 20, cursor: str | None = None
) -> Page[Update]:
    """Newest first."""
    await run.authz.require_read(org.user_id, "can_view_internal", f"project:{project_id}")
    before = decode_cursor(cursor, (datetime.fromisoformat, UUID)) if cursor else None
    async with work(run, org) as tx:
        found = await updates.of_project(
            tx, project_id, before=(before[0], before[1]) if before else None, limit=limit + 1
        )
    items = found[:limit]
    more = len(found) > limit
    return Page(
        items=items, next_cursor=encode_cursor(items[-1].at, items[-1].id) if more else None
    )


@router.post("/projects/{project_id}/updates", status_code=201, operation_id="postProjectUpdate")
async def post_project_update(
    project_id: UUID, body: NewUpdate, org: InOrg, run: Run, once: Repeatable
) -> Update:
    """Says how the project is doing. It stays as posted: a later update follows it."""
    teams = await members.require_lead(run, org, project_id)

    async def put() -> Update:
        await members.lead(tx, project_id, teams)
        return await updates.post(tx, project_id, body.health, body.reason)

    async with work(run, org) as tx:
        return await once.run(tx, body, Update, put)


# --- labels -----------------------------------------------------------------


class LabelName(Body):
    name: str = Field(min_length=1, max_length=50)


async def _keeps_labels(run: Runtime, org: OrgContext, project_id: UUID) -> None:
    await run.authz.require_change(
        org.user_id, "can_edit_any_task", f"project:{project_id}", visible="can_view_internal"
    )


@router.post("/projects/{project_id}/labels", status_code=201, operation_id="createLabel")
async def create_label(
    project_id: UUID, body: LabelName, org: InOrg, run: Run, once: Repeatable
) -> Label:
    await _keeps_labels(run, org, project_id)
    async with work(run, org) as tx:
        return await once.run(tx, body, Label, lambda: labels.create(tx, project_id, body.name))


@router.put("/projects/{project_id}/labels/{label_id}", operation_id="renameLabel")
async def rename_label(
    project_id: UUID, label_id: UUID, body: LabelName, org: InOrg, run: Run
) -> Label:
    await _keeps_labels(run, org, project_id)
    async with work(run, org) as tx:
        return await labels.rename(tx, project_id, label_id, body.name)


@router.delete(
    "/projects/{project_id}/labels/{label_id}", status_code=204, operation_id="removeLabel"
)
async def remove_label(project_id: UUID, label_id: UUID, org: InOrg, run: Run) -> None:
    """Also takes it off every task that has it."""
    await _keeps_labels(run, org, project_id)
    async with work(run, org) as tx:
        await labels.remove(tx, project_id, label_id)
