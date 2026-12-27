from datetime import datetime
from typing import Annotated, Literal, Self
from uuid import UUID

from fastapi import APIRouter, Query, Response
from pydantic import Field, StrictFloat, StrictInt, StringConstraints, model_validator

from core.identity.public import InOrg, OrgContext
from core.kit.api import Body, Limit, Page, conflict, decode_cursor, encode_cursor, etag
from core.kit.errors import Problem, not_found
from core.kit.rich_text import RichText
from core.kit.runtime import Run, Runtime
from core.work import fields, history, members, projects, tasks, trash
from core.work.base import Day, Repeatable, Stale, Version, work
from core.work.history import Change
from core.work.tasks import Rights, Task, TaskDetail
from core.work.trash import Trashed

router = APIRouter()

type Value = (
    StrictInt
    | Annotated[StrictFloat, Field(allow_inf_nan=False)]
    | Annotated[str, StringConstraints(min_length=1, max_length=fields.LONGEST)]
    | None
)
Custom = Annotated[
    dict[UUID, Value],
    Field(max_length=fields.MOST, description="Values of the project's own fields, by field"),
]


ClientNote = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


class NewTask(Body):
    project_id: UUID
    title: str = Field(min_length=1, max_length=500)
    status_id: UUID | None = None
    priority: int = Field(default=2, ge=0, le=3, description="0 critical, 3 low")
    owner_id: UUID | None = None
    start_on: Day | None = None
    due_on: Day | None = None
    milestone: bool = Field(default=False, description="Has a due date and no start")
    estimate_secs: int | None = Field(default=None, ge=0, le=2**31 - 1)
    description: RichText = None
    parent_id: UUID | None = None
    contributor_ids: list[UUID] = Field(default=[], max_length=50)
    label_ids: list[UUID] = Field(default=[], max_length=50)
    custom: Custom = Field(default={})


class Beside(Body):
    """Puts a task right before or right after another one of its project."""

    side: Literal["before", "after"]
    task_id: UUID


type Place = Beside | None


class TaskChange(Body):
    """Send only the fields to change, in `custom` too. A null clears an optional field."""

    title: str | None = Field(default=None, min_length=1, max_length=500)
    status_id: UUID | None = None
    priority: int | None = Field(default=None, ge=0, le=3)
    owner_id: UUID | None = None
    start_on: Day | None = None
    due_on: Day | None = None
    milestone: bool = Field(default=False, description="Setting it takes the start date away")
    estimate_secs: int | None = Field(default=None, ge=0, le=2**31 - 1)
    description: RichText = None
    parent_id: UUID | None = None
    contributor_ids: list[UUID] = Field(default=[], max_length=50)
    label_ids: list[UUID] = Field(default=[], max_length=50)
    custom: Custom = Field(default={})
    client_visible: bool = Field(
        default=False, description="Clients see its title, date, how far it is and the note"
    )
    client_note: ClientNote | None = None
    waits_for_client: bool = Field(default=False, description="Only while clients can see it")
    needs_approval: bool = Field(
        default=False, description="A milestone that is only done once the client approved it"
    )
    place: Place = Field(default=None, description="Next to which task it should stand")

    @model_validator(mode="after")
    def _required_stay_set(self) -> Self:
        if "place" in self.model_fields_set and self.place is None:
            raise ValueError("place cannot be empty")
        for f in ("title", "status_id", "priority"):
            if f in self.model_fields_set and getattr(self, f) is None:
                raise ValueError(f"{f} cannot be empty")
        return self


async def readable(run: Runtime, org: OrgContext, task_id: UUID) -> TaskDetail:
    async with work(run, org) as tx:
        task = await tasks.get(tx, task_id)
    if task is None:
        raise not_found()
    await run.authz.require_read(org.user_id, "can_view_internal", f"project:{task.project_id}")
    return task


async def rights_in(
    run: Runtime, org: OrgContext, project_id: UUID, to: Literal["edit", "trash"] = "edit"
) -> Rights:
    project = f"project:{project_id}"
    if await run.authz.allowed(org.user_id, f"can_{to}_any_task", project, change=True):
        return Rights(any_task=True, own_tasks=True)
    await run.authz.require_change(
        org.user_id, f"can_{to}_own_task", project, visible="can_view_internal"
    )
    return Rights(any_task=False, own_tasks=True)


@router.post("/tasks", status_code=201, operation_id="createTask")
async def create_task(
    body: NewTask, org: InOrg, run: Run, once: Repeatable, response: Response
) -> TaskDetail:
    project = f"project:{body.project_id}"
    await run.authz.require_change(
        org.user_id, "can_create_task", project, visible="can_view_internal"
    )
    # Someone is always accountable, so a task without a named owner belongs to its creator
    owner = body.owner_id if "owner_id" in body.model_fields_set else org.user_id
    if owner not in (None, org.user_id) or set(body.contributor_ids) - {org.user_id}:
        await run.authz.require_change(
            org.user_id, "can_edit_any_task", project, visible="can_view_internal"
        )
    values = body.model_dump(exclude={"project_id"}) | {"owner_id": owner}
    staff = await members.staff_of(run, org.org_id, body.project_id)
    async with work(run, org) as tx:
        task = await once.run(
            tx, body, TaskDetail, lambda: tasks.create(tx, body.project_id, values, staff)
        )
    response.headers["ETag"] = etag(task.version)
    return task


class TaskPage(Page[Task]):
    """`seq` numbers the last change that is certainly in here. Realtime counts the same way, so a
    screen knows whether it missed any."""

    seq: int


@router.get("/tasks", operation_id="listTasks")
async def list_tasks(
    project_id: UUID, org: InOrg, run: Run,
    limit: Annotated[int, Query(ge=1, le=1000)] = 50, cursor: str | None = None,
) -> TaskPage:  # fmt: skip
    after = decode_cursor(cursor, (str, UUID)) if cursor else None
    await run.authz.require_read(org.user_id, "can_view_internal", f"project:{project_id}")
    async with work(run, org) as tx:
        # Before the tasks: a change in between then counts as missed, not as seen
        seq = await projects.last_event_number(tx, project_id)
        found = await tasks.in_project(
            tx, project_id, after=(after[0], after[1]) if after else None, limit=limit + 1
        )
    items = found[:limit]
    more = len(found) > limit
    return TaskPage(
        items=items,
        next_cursor=encode_cursor(items[-1].rank, items[-1].id) if more else None,
        seq=seq,
    )


@router.get("/tasks/{task_id}", operation_id="getTask")
async def get_task(task_id: UUID, org: InOrg, run: Run, response: Response) -> TaskDetail:
    task = await readable(run, org, task_id)
    response.headers["ETag"] = etag(task.version)
    return task


@router.get("/tasks/{task_id}/history", operation_id="listTaskHistory")
async def list_task_history(
    task_id: UUID, org: InOrg, run: Run, limit: Limit = 50, cursor: str | None = None
) -> Page[Change]:
    """Newest first."""
    task = await readable(run, org, task_id)
    before = decode_cursor(cursor, (datetime.fromisoformat, UUID)) if cursor else None
    async with work(run, org) as tx:
        found = await history.of_task(
            tx, task_id, before=(before[0], before[1]) if before else None, limit=limit + 1
        )
    more = len(found) > limit
    others = [f"project:{p}" for p in history.elsewhere(found, task.project_id)]
    seen = await run.authz.which(org.user_id, "can_view_internal", others)
    items = history.veiled(
        found[:limit], {task.project_id} | {UUID(o.partition(":")[2]) for o in seen}
    )
    return Page(
        items=items, next_cursor=encode_cursor(items[-1].at, items[-1].id) if more else None
    )


@router.patch("/tasks/{task_id}", operation_id="changeTask")
async def change_task(
    task_id: UUID, body: TaskChange, org: InOrg, run: Run, version: Version, response: Response
) -> TaskDetail:
    async with work(run, org) as tx:
        task = await tasks.get(tx, task_id)
    if task is None:
        raise not_found()
    values = body.model_dump(exclude_unset=True, exclude={"place"})
    beside = (body.place.side, body.place.task_id) if body.place else None
    rights = await rights_in(run, org, task.project_id)
    if not tasks.may_change(rights, org.user_id, task, values):
        raise Problem(403, "not_allowed", "Your role does not allow this")
    staff = await members.staff_of(run, org.org_id, task.project_id)
    try:
        async with work(run, org) as tx:
            new = await tasks.change(tx, task, version, values, staff, beside)
    except Stale as e:
        raise conflict(e.current, e.version) from e
    response.headers["ETag"] = etag(new.version)
    return new


# --- trash ------------------------------------------------------------------


@router.delete("/tasks/{task_id}", status_code=204, operation_id="trashTask")
async def trash_task(task_id: UUID, org: InOrg, run: Run) -> None:
    """Its subtasks go along. All can be restored for 30 days."""
    task = await readable(run, org, task_id)
    rights = await rights_in(run, org, task.project_id, "trash")
    async with work(run, org) as tx:
        await trash.put(tx, rights, task.project_id, task_id)


@router.post("/tasks/{task_id}/restore", operation_id="restoreTask")
async def restore_task(task_id: UUID, org: InOrg, run: Run, response: Response) -> TaskDetail:
    """The subtasks that went along come back too."""
    async with work(run, org) as tx:
        project_id = await trash.project_of(tx, task_id)
    rights = await rights_in(run, org, project_id, "trash")
    async with work(run, org) as tx:
        task = await trash.restore(tx, rights, project_id, task_id)
    response.headers["ETag"] = etag(task.version)
    return task


@router.get("/projects/{project_id}/trash", operation_id="listTrash")
async def list_trash(
    project_id: UUID, org: InOrg, run: Run, limit: Limit = 50, cursor: str | None = None
) -> Page[Trashed]:
    """Newest first. Contributors see only what they deleted themselves."""
    rights = await rights_in(run, org, project_id, "trash")
    before = decode_cursor(cursor, (datetime.fromisoformat, UUID)) if cursor else None
    async with work(run, org) as tx:
        found = await trash.of_project(
            tx, rights, project_id,
            before=(before[0], before[1]) if before else None, limit=limit + 1,
        )  # fmt: skip
    items = found[:limit]
    more = len(found) > limit
    return Page(
        items=items,
        next_cursor=encode_cursor(items[-1].deleted_at, items[-1].id) if more else None,
    )
