from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from core.identity.public import InOrg, OrgContext
from core.kit.api import Body, conflict
from core.kit.runtime import Run, Runtime
from core.work import filters, views
from core.work.base import Repeatable, Stale, Version, work
from core.work.filters import Filter
from core.work.views import SavedView, Settings

router = APIRouter()


class Asked(Filter):
    project_id: UUID
    today: date = Field(description="The date where the reader is")


class Matching(BaseModel):
    """The tasks that match, in the order to show them."""

    ids: list[UUID]


@router.get("/matching-tasks", operation_id="listMatchingTasks")
async def list_matching_tasks(asked: Annotated[Asked, Query()], org: InOrg, run: Run) -> Matching:
    await run.authz.require_read(org.user_id, "can_view_internal", f"project:{asked.project_id}")
    async with work(run, org) as tx:
        return Matching(ids=await filters.matching(tx, asked.project_id, asked, asked.today))


# --- saved views ------------------------------------------------------------


class View(Body):
    name: str = Field(min_length=1, max_length=60)
    shared: bool = Field(default=False, description="Everyone on the project sees it")
    settings: Settings


async def _may_see(run: Runtime, org: OrgContext, project_id: UUID) -> None:
    await run.authz.require_read(org.user_id, "can_view_internal", f"project:{project_id}")


async def _may_share(run: Runtime, org: OrgContext, project_id: UUID) -> None:
    await run.authz.require_change(
        org.user_id, "can_edit_any_task", f"project:{project_id}", visible="can_view_internal"
    )


async def _may_touch(run: Runtime, org: OrgContext, project_id: UUID, view_id: UUID) -> SavedView:
    """Someone's own is theirs. A shared one belongs to the leads and managers."""
    await _may_see(run, org, project_id)
    async with work(run, org) as tx:
        view = await views.get(tx, project_id, view_id)
    if view.shared:
        await _may_share(run, org, project_id)
    return view


@router.get("/projects/{project_id}/views", operation_id="listViews")
async def list_views(project_id: UUID, org: InOrg, run: Run) -> list[SavedView]:
    """The shared ones first, then your own."""
    await _may_see(run, org, project_id)
    async with work(run, org) as tx:
        return await views.of_project(tx, project_id)


@router.post("/projects/{project_id}/views", status_code=201, operation_id="saveView")
async def save_view(
    project_id: UUID, body: View, org: InOrg, run: Run, once: Repeatable
) -> SavedView:
    await (_may_share if body.shared else _may_see)(run, org, project_id)
    async with work(run, org) as tx:
        return await once.run(
            tx, body, SavedView,
            lambda: views.add(tx, project_id, body.name, body.shared, body.settings),
        )  # fmt: skip


@router.put("/projects/{project_id}/views/{view_id}", operation_id="changeView")
async def change_view(
    project_id: UUID, view_id: UUID, body: View, org: InOrg, run: Run, version: Version
) -> SavedView:
    now = await _may_touch(run, org, project_id, view_id)
    if body.shared and not now.shared:
        await _may_share(run, org, project_id)
    try:
        async with work(run, org) as tx:
            return await views.change(
                tx, project_id, view_id, version,
                name=body.name, shared=body.shared, settings=body.settings,
            )  # fmt: skip
    except Stale as e:
        raise conflict(e.current, e.version) from e


@router.delete("/projects/{project_id}/views/{view_id}", status_code=204, operation_id="removeView")
async def remove_view(project_id: UUID, view_id: UUID, org: InOrg, run: Run) -> None:
    await _may_touch(run, org, project_id, view_id)
    async with work(run, org) as tx:
        await views.remove(tx, project_id, view_id)
