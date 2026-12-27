from collections.abc import Mapping
from typing import Annotated, Self
from uuid import UUID

from fastapi import APIRouter
from pydantic import Field, model_validator

from core.identity.public import InOrg, OrgContext
from core.kit.api import Body
from core.kit.runtime import Run, Runtime
from core.work import bulk, dependencies, members, moving
from core.work.base import MANY_AT_ONCE, Day, Repeatable, work
from core.work.bulk import BulkChange, Lists, Outcome
from core.work.moving import Fit
from core.work.tasks import Rights
from core.work.tasks_api import Custom, rights_in

router = APIRouter()


class Picked(Body):
    id: UUID
    version: int = Field(description="As the person saw it. A task changed since is left alone")


class Many(Body):
    tasks: list[Picked] = Field(min_length=1, max_length=bulk.MOST)

    @property
    def wanted(self) -> Mapping[UUID, int]:
        return {t.id: t.version for t in self.tasks}


Ids = Annotated[list[UUID], Field(max_length=50)]


class BulkValues(Body):
    """Send only the fields to change. A null clears an optional field."""

    status_id: UUID | None = None
    priority: int | None = Field(default=None, ge=0, le=3)
    owner_id: UUID | None = None
    start_on: Day | None = None
    due_on: Day | None = None
    estimate_secs: int | None = Field(default=None, ge=0, le=2**31 - 1)
    client_visible: bool = False
    custom: Custom = Field(default={})
    add_contributor_ids: Ids = Field(default=[])
    remove_contributor_ids: Ids = Field(default=[])
    add_label_ids: Ids = Field(default=[])
    remove_label_ids: Ids = Field(default=[])

    @model_validator(mode="after")
    def _something(self) -> Self:
        if not self.model_fields_set:
            raise ValueError("say what to change")
        for f in ("status_id", "priority"):
            if f in self.model_fields_set and getattr(self, f) is None:
                raise ValueError(f"{f} cannot be empty")
        return self


class BulkEdit(Many):
    values: BulkValues


class BulkMove(Many):
    to_project_id: UUID
    statuses: dict[UUID, UUID] = Field(
        default={}, max_length=50,
        description="Which status becomes which there. Others go by name, then by kind",
    )  # fmt: skip


class FitQuestion(Body):
    task_ids: list[UUID] = Field(min_length=1, max_length=bulk.MOST)
    to_project_id: UUID


async def _may_edit_all(run: Runtime, org: OrgContext, *projects: UUID) -> None:
    for p in projects:
        await run.authz.require_change(
            org.user_id, "can_edit_any_task", f"project:{p}", visible="can_view_internal"
        )


async def _may_copy(run: Runtime, org: OrgContext, source: UUID, target: UUID) -> Rights:
    """Whoever may see the tasks can copy them to where they may create some."""
    await run.authz.require_read(org.user_id, "can_view_internal", f"project:{source}")
    there = f"project:{target}"
    await run.authz.require_change(
        org.user_id, "can_create_task", there, visible="can_view_internal"
    )
    any_task = await run.authz.allowed(org.user_id, "can_edit_any_task", there, change=True)
    return Rights(any_task=any_task, own_tasks=True)


@router.post(
    "/projects/{project_id}/bulk-edit", operation_id="editTasks", dependencies=MANY_AT_ONCE
)
async def edit_tasks(
    project_id: UUID, body: BulkEdit, org: InOrg, run: Run, once: Repeatable
) -> Outcome:
    rights = await rights_in(run, org, project_id)
    lists = set(Lists._fields)
    values = body.values.model_dump(exclude_unset=True, exclude=lists)
    add_or_remove = Lists(**body.values.model_dump(include=lists))
    staff = await members.staff_of(run, org.org_id, project_id)
    async with work(run, org) as tx:
        return await once.run(
            tx, body, Outcome,
            lambda: bulk.edit(tx, rights, project_id, body.wanted, values, add_or_remove, staff),
        )  # fmt: skip


@router.post(
    "/projects/{project_id}/bulk-trash", operation_id="trashTasks", dependencies=MANY_AT_ONCE
)
async def trash_tasks(
    project_id: UUID, body: Many, org: InOrg, run: Run, once: Repeatable
) -> Outcome:
    """Subtasks go along. All can be restored for 30 days."""
    rights = await rights_in(run, org, project_id, "trash")
    async with work(run, org) as tx:
        return await once.run(
            tx, body, Outcome, lambda: bulk.put_in_trash(tx, rights, project_id, body.wanted)
        )


@router.post("/projects/{project_id}/bulk-fit", operation_id="checkFit", dependencies=MANY_AT_ONCE)
async def check_fit(project_id: UUID, body: FitQuestion, org: InOrg, run: Run) -> Fit:
    """What would become of these tasks in another project. Changes nothing."""
    await _may_copy(run, org, project_id, body.to_project_id)
    staff = await members.staff_of(run, org.org_id, body.to_project_id)
    async with work(run, org) as tx:
        to = await moving.translation(tx, project_id, body.to_project_id, staff)
        going = await moving.trees(tx, project_id, body.task_ids)
        return moving.fit(going, to, await dependencies.crossing(tx, [t.id for t in going]))


@router.post(
    "/projects/{project_id}/bulk-move", operation_id="moveTasks", dependencies=MANY_AT_ONCE
)
async def move_tasks(
    project_id: UUID, body: BulkMove, org: InOrg, run: Run, once: Repeatable
) -> Outcome:
    """Subtasks go along, and each task gets a new number there."""
    target = body.to_project_id
    await _may_edit_all(run, org, project_id, target)
    staff = await members.staff_of(run, org.org_id, target)
    async with work(run, org) as tx:
        return await once.run(
            tx, body, Outcome,
            lambda: bulk.move(tx, project_id, body.wanted, target, staff, body.statuses),
        )  # fmt: skip


@router.post(
    "/projects/{project_id}/bulk-copy", operation_id="copyTasks", dependencies=MANY_AT_ONCE
)
async def copy_tasks(
    project_id: UUID, body: BulkMove, org: InOrg, run: Run, once: Repeatable
) -> Outcome:
    """Into the same project or another one, subtasks included. Without the right to assign work
    there, the copies belong to whoever makes them."""
    target = body.to_project_id
    rights = await _may_copy(run, org, project_id, target)
    staff = await members.staff_of(run, org.org_id, target)
    async with work(run, org) as tx:
        return await once.run(
            tx, body, Outcome,
            lambda: bulk.copy(tx, rights, project_id, body.wanted, target, staff, body.statuses),
        )  # fmt: skip


@router.get("/projects/{project_id}/bulk-changes", operation_id="listBulkChanges")
async def list_bulk_changes(project_id: UUID, org: InOrg, run: Run) -> list[BulkChange]:
    """What you can still undo here, newest first."""
    await run.authz.require_read(org.user_id, "can_view_internal", f"project:{project_id}")
    async with work(run, org) as tx:
        return await bulk.recent(tx, project_id)


@router.post(
    "/bulk-changes/{change_id}/undo", operation_id="undoBulkChange", dependencies=MANY_AT_ONCE
)
async def undo_bulk_change(change_id: UUID, org: InOrg, run: Run) -> Outcome:
    """Your own, within 24 hours. What someone changed since stays, and the answer names it."""
    async with work(run, org) as tx:
        change = await bulk.mine(tx, change_id)
    here, there = change.project_id, change.to_project_id
    if change.kind == "edit":
        rights = await rights_in(run, org, here)
        staff = await members.staff_of(run, org.org_id, here)
        async with work(run, org) as tx:
            return await bulk.undo_edit(tx, rights, change, staff)
    if change.kind == "plan":
        await _may_edit_all(run, org, here)
        async with work(run, org) as tx:
            return await bulk.undo_plan(tx, change)
    if change.kind == "trash":
        rights = await rights_in(run, org, here, "trash")
        async with work(run, org) as tx:
            return await bulk.undo_trash(tx, rights, change)
    assert there is not None  # noqa: S101
    if change.kind == "copy":
        rights = await rights_in(run, org, there, "trash")
        async with work(run, org) as tx:
            return await bulk.undo_copy(tx, rights, change)
    await _may_edit_all(run, org, here, there)
    staff = await members.staff_of(run, org.org_id, here)
    async with work(run, org) as tx:
        return await bulk.undo_move(tx, change, staff)
