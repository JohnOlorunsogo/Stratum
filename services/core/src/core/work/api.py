import asyncio
from contextlib import AbstractAsyncContextManager
from datetime import date
from typing import Annotated, Self
from uuid import UUID

from fastapi import APIRouter, Depends, Response
from pydantic import Field, model_validator

from core.identity.public import InOrg, OrgContext
from core.kit.api import (
    Body,
    Idempotency,
    Limit,
    Page,
    conflict,
    decode_cursor,
    encode_cursor,
    etag,
    if_match,
)
from core.kit.db import Module, Tx
from core.kit.errors import Problem, not_found
from core.kit.runtime import Run, Runtime
from core.work import service
from core.work.service import Project, ProjectDetail, StaleVersion, Task, Visibility

router = APIRouter(prefix="/v1/orgs/{org_id}", tags=["work"])
Repeatable = Annotated[Idempotency, Depends()]
Version = Annotated[int, Depends(if_match)]


def _work(run: Runtime, org: OrgContext) -> AbstractAsyncContextManager[Tx]:
    return run.db.transaction(Module.WORK, org_id=org.org_id, user_id=org.user_id)


class NewProject(Body):
    name: str = Field(min_length=1, max_length=200)
    code: str = Field(pattern=r"^[A-Z][A-Z0-9]{1,9}$", description="Prefix for task numbers")
    visibility: Visibility = "private"


class NewTask(Body):
    project_id: UUID
    title: str = Field(min_length=1, max_length=500)
    status_id: UUID | None = None
    priority: int = Field(default=2, ge=0, le=3, description="0 critical, 3 low")
    owner_id: UUID | None = None
    start_on: date | None = None
    due_on: date | None = None
    estimate_secs: int | None = Field(default=None, ge=0, le=2**31 - 1)


class TaskChange(Body):
    """Send only the fields to change. A null clears an optional field."""

    title: str | None = Field(default=None, min_length=1, max_length=500)
    status_id: UUID | None = None
    priority: int | None = Field(default=None, ge=0, le=3)
    owner_id: UUID | None = None
    start_on: date | None = None
    due_on: date | None = None
    estimate_secs: int | None = Field(default=None, ge=0, le=2**31 - 1)

    @model_validator(mode="after")
    def _required_stay_set(self) -> Self:
        for f in ("title", "status_id", "priority"):
            if f in self.model_fields_set and getattr(self, f) is None:
                raise ValueError(f"{f} cannot be empty")
        return self


class ProjectView(ProjectDetail):
    """`actions` lists what the caller may do, so screens offer only what will work."""

    actions: list[str]


SCREEN_ACTIONS = ("can_create_task", "can_edit_any_task", "can_edit_own_task")

# Assigning people and changing dates belong to leads and managers
LEAD_FIELDS = {"owner_id", "start_on", "due_on"}


@router.post("/projects", status_code=201, operation_id="createProject")
async def create_project(body: NewProject, org: InOrg, run: Run, once: Repeatable) -> ProjectDetail:
    await run.authz.require_change(
        org.user_id, "can_create_project", f"organization:{org.org_id}", visible="can_list_people"
    )
    async with _work(run, org) as tx:
        return await once.run(
            tx,
            body,
            ProjectDetail,
            lambda: service.create_project(
                tx,
                run.authz,
                name=body.name,
                code=body.code,
                visibility=body.visibility,
                lead=org.user_id,
            ),
        )


@router.get("/projects", operation_id="listProjects")
async def list_projects(
    org: InOrg, run: Run, limit: Limit = 50, cursor: str | None = None
) -> Page[Project]:
    after = decode_cursor(cursor, (str, UUID)) if cursor else None
    visible = await run.authz.list_objects(org.user_id, "can_view_internal", "project")
    async with _work(run, org) as tx:
        found = await service.list_projects(
            tx, visible, after=(after[0], after[1]) if after else None, limit=limit + 1
        )
    items = found[:limit]
    more = len(found) > limit
    return Page(
        items=items, next_cursor=encode_cursor(items[-1].name, items[-1].id) if more else None
    )


@router.get("/projects/{project_id}", operation_id="getProject")
async def get_project(project_id: UUID, org: InOrg, run: Run) -> ProjectView:
    await run.authz.require_read(org.user_id, "can_view_internal", f"project:{project_id}")
    async with _work(run, org) as tx:
        project = await service.get_project(tx, project_id)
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


@router.post("/tasks", status_code=201, operation_id="createTask")
async def create_task(
    body: NewTask, org: InOrg, run: Run, once: Repeatable, response: Response
) -> Task:
    project = f"project:{body.project_id}"
    await run.authz.require_change(
        org.user_id, "can_create_task", project, visible="can_view_internal"
    )
    # Someone is always accountable, so a task without a named owner belongs to its creator
    owner = body.owner_id if "owner_id" in body.model_fields_set else org.user_id
    if owner not in (None, org.user_id):
        await run.authz.require_change(
            org.user_id, "can_edit_any_task", project, visible="can_view_internal"
        )
    values = body.model_dump(exclude={"project_id"}) | {"owner_id": owner}
    async with _work(run, org) as tx:
        task = await once.run(
            tx, body, Task, lambda: service.create_task(tx, body.project_id, values)
        )
    response.headers["ETag"] = etag(task.version)
    return task


@router.get("/tasks", operation_id="listTasks")
async def list_tasks(
    project_id: UUID, org: InOrg, run: Run, limit: Limit = 50, cursor: str | None = None
) -> Page[Task]:
    after = decode_cursor(cursor, (str, UUID)) if cursor else None
    await run.authz.require_read(org.user_id, "can_view_internal", f"project:{project_id}")
    async with _work(run, org) as tx:
        found = await service.list_tasks(
            tx, project_id, after=(after[0], after[1]) if after else None, limit=limit + 1
        )
    items = found[:limit]
    more = len(found) > limit
    return Page(
        items=items, next_cursor=encode_cursor(items[-1].rank, items[-1].id) if more else None
    )


@router.get("/tasks/{task_id}", operation_id="getTask")
async def get_task(task_id: UUID, org: InOrg, run: Run, response: Response) -> Task:
    async with _work(run, org) as tx:
        task = await service.get_task(tx, task_id)
    if task is None:
        raise not_found()
    await run.authz.require_read(org.user_id, "can_view_internal", f"project:{task.project_id}")
    response.headers["ETag"] = etag(task.version)
    return task


@router.patch("/tasks/{task_id}", operation_id="changeTask")
async def change_task(
    task_id: UUID, body: TaskChange, org: InOrg, run: Run, version: Version, response: Response
) -> Task:
    async with _work(run, org) as tx:
        task = await service.get_task(tx, task_id)
    if task is None:
        raise not_found()
    project, values = f"project:{task.project_id}", body.model_dump(exclude_unset=True)
    if not await run.authz.allowed(org.user_id, "can_edit_any_task", project, change=True):
        await run.authz.require_change(
            org.user_id, "can_edit_own_task", project, visible="can_view_internal"
        )
        lead_only = {f for f in LEAD_FIELDS & values.keys() if values[f] != getattr(task, f)}
        if task.owner_id != org.user_id or lead_only:
            raise Problem(403, "not_allowed", "Your role does not allow this")
    try:
        async with _work(run, org) as tx:
            new = await service.change_task(tx, task, version, values)
    except StaleVersion as e:
        raise conflict(e.current, e.current.version) from e
    response.headers["ETag"] = etag(new.version)
    return new
