import asyncio
from collections.abc import Iterator
from datetime import UTC, date, datetime
from typing import Annotated, Any, Self
from uuid import UUID

from fastapi import APIRouter, Query
from fastapi.responses import StreamingResponse
from pydantic import Field, model_validator

from core.identity.public import InOrg, OrgContext, names, roles_of, team_names, teams_of
from core.kit import audit
from core.kit.api import Body, Limit, Page, conflict, decode_cursor, encode_cursor
from core.kit.errors import Problem, not_found
from core.kit.limits import HEAVY
from core.kit.runtime import Run, Runtime
from core.work import (
    export,
    fields,
    labels,
    lifecycle,
    members,
    outline,
    projects,
    starters,
    summary,
    templates,
    updates,
    workflow,
)
from core.work.base import Day, Repeatable, Stale, Version, work
from core.work.clients import Currency
from core.work.fields import CustomField, Kind
from core.work.labels import Label
from core.work.lifecycle import DeletedProject
from core.work.members_api import administrator
from core.work.projects import (
    Category,
    Health,
    Project,
    ProjectDetail,
    ProjectStatus,
    Start,
    Status,
    Visibility,
    Wanted,
)
from core.work.summary import ProjectSummary
from core.work.updates import Update

router = APIRouter()


class RolePerson(Body):
    key: str = Field(max_length=200)
    user_id: UUID


class NewProject(Body):
    name: str = Field(min_length=1, max_length=200)
    code: str = Field(pattern=r"^[A-Z][A-Z0-9]{1,9}$", description="Prefix for task numbers")
    visibility: Visibility = "private"
    client_id: UUID | None = None
    # At most one of these three. Without any it is blank
    template_version_id: UUID | None = None
    copy_of: UUID | None = Field(default=None, description="A project of the organization")
    starter: str | None = Field(
        default=None, max_length=40, description="A plan that comes with Stratum, by its key"
    )
    start_on: Day | None = Field(
        default=None, description="Without it, tasks from a template or copy have no dates"
    )
    people: list[RolePerson] = Field(
        default=[], max_length=1000,
        description="Who takes which role. They join the project as contributors",
    )  # fmt: skip

    @model_validator(mode="after")
    def _one_source(self) -> Self:
        sources = [s for s in (self.template_version_id, self.copy_of, self.starter) if s]
        if len(sources) > 1:
            raise ValueError("choose one thing to start from")
        if self.people and not sources:
            raise ValueError("a blank project has no roles")
        if len({p.key for p in self.people}) != len(self.people):
            raise ValueError("fill each role once")
        return self


class ProjectChange(Body):
    """Send only the fields to change. A null clears an optional field."""

    name: str = Field(default="", min_length=1, max_length=200)
    client_id: UUID | None = None
    lead_id: UUID | None = None
    start_on: Day | None = None
    due_on: Day | None = None
    status: ProjectStatus = "active"
    visibility: Visibility = "private"
    description: str = Field(default="", max_length=5000)
    calendar_id: UUID | None = None

    @model_validator(mode="after")
    def _someone_leads(self) -> Self:
        if "lead_id" in self.model_fields_set and self.lead_id is None:
            raise ValueError("lead_id cannot be empty")
        return self


class ProjectView(ProjectDetail):
    """`actions` lists what the caller may do, so screens offer only what will work."""

    actions: list[str]


SCREEN_ACTIONS = (
    "can_create_task", "can_edit_any_task", "can_edit_own_task", "can_trash_any_task",
    "can_trash_own_task", "can_manage", "can_log_time", "can_approve_time", "can_view_budget",
    "can_comment_internal", "can_share_with_client",
)  # fmt: skip
# An archived project can only be looked after, not worked on
ARCHIVED_ACTIONS = ("can_manage", "can_view_budget")


async def may_create_projects(org: OrgContext, run: Runtime) -> None:
    await run.authz.require_change(
        org.user_id, "can_create_project", f"organization:{org.org_id}", visible="can_list_people"
    )
    if org.role == "member" and not org.members_create_projects:
        raise Problem(403, "administrators_only", "Ask an administrator to create projects")


@router.post("/projects", status_code=201, operation_id="createProject")
async def create_project(body: NewProject, org: InOrg, run: Run, once: Repeatable) -> ProjectDetail:
    await may_create_projects(org, run)
    if body.template_version_id or body.copy_of or body.starter:
        await run.limits.hit(HEAVY, str(org.user_id))
    if body.copy_of:
        await run.authz.require_read(org.user_id, "can_view_internal", f"project:{body.copy_of}")
    people = {p.key: p.user_id for p in body.people}
    roles = await roles_of(run, org.org_id, set(people.values()))
    if set(people.values()) - set(roles):
        raise Problem(422, "not_a_member", "Invite this person to the organization first")
    if "guest" in roles.values():
        raise Problem(422, "guest", "Guests can only be on a project as its client")
    basics: Any = {
        "name": body.name, "code": body.code, "visibility": body.visibility,
        "lead": org.user_id, "client_id": body.client_id,
    }  # fmt: skip

    async def make() -> ProjectDetail:
        if body.copy_of:
            draft = await outline.of_project(tx, body.copy_of)
        elif body.template_version_id:
            draft = await templates.draft(tx, body.template_version_id)
        elif body.starter:
            draft = starters.draft(body.starter)
        else:
            return await projects.create(
                tx, run.authz, **basics, start=Start(start_on=body.start_on)
            )
        return await outline.build(
            tx, run.authz, draft, **basics, start_on=body.start_on, people=people,
            template_version_id=body.template_version_id,
        )  # fmt: skip

    async with work(run, org) as tx:
        return await once.run(tx, body, ProjectDetail, make)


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
    archived: bool = False,
) -> Page[Project]:  # fmt: skip
    wanted = Wanted(q=q, status=status, client_id=client_id, mine=mine, archived=archived)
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
    asked = ARCHIVED_ACTIONS if project.archived_at else SCREEN_ACTIONS
    held = await asyncio.gather(
        *(run.authz.allowed(org.user_id, a, f"project:{project_id}", change=False) for a in asked)
    )
    actions = [a for a, yes in zip(asked, held, strict=True) if yes]
    return ProjectView(**project.model_dump(), actions=actions)


@router.get("/projects/{project_id}/summary", operation_id="getProjectSummary")
async def get_project_summary(
    project_id: UUID, today: date, org: InOrg, run: Run
) -> ProjectSummary:
    """Send the date it is where the reader is, because that decides what is late."""
    await run.authz.require_read(org.user_id, "can_view_internal", f"project:{project_id}")
    async with work(run, org) as tx:
        if await projects.get(tx, project_id) is None:
            raise not_found()
        return await summary.of_project(tx, project_id, today)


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


# --- archive, trash and export ----------------------------------------------


async def _archive(project_id: UUID, org: OrgContext, run: Runtime, wanted: bool) -> ProjectView:
    teams = await members.require_lead(run, org, project_id)
    async with work(run, org) as tx:
        await members.lead(tx, project_id, teams, archived_too=True)
        await lifecycle.archive(tx, project_id, wanted)
    return await _view(run, org, project_id)


@router.post("/projects/{project_id}/archive", operation_id="archiveProject")
async def archive_project(project_id: UUID, org: InOrg, run: Run) -> ProjectView:
    """Everyone keeps seeing it, and nobody can change it. Its members can still be managed."""
    return await _archive(project_id, org, run, True)


@router.post("/projects/{project_id}/unarchive", operation_id="unarchiveProject")
async def unarchive_project(project_id: UUID, org: InOrg, run: Run) -> ProjectView:
    return await _archive(project_id, org, run, False)


@router.delete("/projects/{project_id}", status_code=204, operation_id="deleteProject")
async def delete_project(project_id: UUID, org: InOrg, run: Run) -> None:
    """Closes it to everyone. A lead or an administrator can restore it for 30 days."""
    teams = await members.require_lead(run, org, project_id)
    async with work(run, org) as tx:
        await members.lead(tx, project_id, teams, archived_too=True)
        await lifecycle.delete(tx, run.authz, project_id)


async def _restorer(run: Runtime, org: OrgContext) -> list[UUID] | None:
    """The caller's teams, or None for an administrator, as `lifecycle.restore` wants it."""
    if await run.authz.allowed(
        org.user_id, "can_administer", f"organization:{org.org_id}", change=True
    ):
        await administrator(run, org)
        return None
    return await teams_of(run, org.org_id, org.user_id)


@router.get("/deleted-projects", operation_id="listDeletedProjects")
async def list_deleted_projects(org: InOrg, run: Run) -> list[DeletedProject]:
    """Those the caller led, or all of them for an administrator: their names, nothing else."""
    teams = await _restorer(run, org)
    async with work(run, org) as tx:
        return await lifecycle.deleted(tx, teams)


@router.post("/projects/{project_id}/restore", status_code=204, operation_id="restoreProject")
async def restore_project(project_id: UUID, org: InOrg, run: Run) -> None:
    """Its members have it back as it was. An administrator who was not one still is not."""
    teams = await _restorer(run, org)
    async with work(run, org) as tx:
        await lifecycle.restore(tx, run.authz, project_id, teams)


@router.post(
    "/projects/{project_id}/export", operation_id="exportProject",
    response_class=StreamingResponse,
    responses={200: {"content": {"application/zip": {}}}},
)  # fmt: skip
async def export_project(project_id: UUID, org: InOrg, run: Run) -> StreamingResponse:
    """A ZIP file: the project as JSON, its tasks and their history as CSV."""
    teams = await members.require_lead(run, org, project_id)
    async with work(run, org) as tx:
        await members.lead(tx, project_id, teams, archived_too=True)
        people = await export.people_in(tx, project_id)
        inside = {
            m.principal_id for m in await members.rows(tx, project_id) if m.principal_kind == "team"
        }
    known = await names(run, org.org_id, people) | await team_names(run, org.org_id, inside)
    async with work(run, org) as tx:
        file = await export.write(tx, project_id, known)
        await audit.record(tx, "project.exported", target=project_id, kind="project")

    def parts() -> Iterator[bytes]:
        with file:
            while part := file.read(65_536):
                yield part

    name = f"project-{datetime.now(UTC):%Y-%m-%d}.zip"
    return StreamingResponse(
        parts(), media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )  # fmt: skip


# --- statuses of tasks ------------------------------------------------------


class StatusName(Body):
    name: str = Field(min_length=1, max_length=60)


class NewStatus(StatusName):
    category: Category


class StatusOrder(Body):
    ids: list[UUID] = Field(max_length=workflow.MOST)


@router.post("/projects/{project_id}/statuses", status_code=201, operation_id="createStatus")
async def create_status(
    project_id: UUID, body: NewStatus, org: InOrg, run: Run, once: Repeatable
) -> Status:
    teams = await members.require_lead(run, org, project_id)

    async def put() -> Status:
        await members.lead(tx, project_id, teams)
        return await workflow.add(tx, project_id, body.name, body.category)

    async with work(run, org) as tx:
        return await once.run(tx, body, Status, put)


@router.put("/projects/{project_id}/statuses/order", operation_id="orderStatuses")
async def order_statuses(project_id: UUID, body: StatusOrder, org: InOrg, run: Run) -> list[Status]:
    """Send every status of the project, in the order to show them."""
    teams = await members.require_lead(run, org, project_id)
    async with work(run, org) as tx:
        await members.lead(tx, project_id, teams)
        return await workflow.reorder(tx, project_id, body.ids)


@router.put("/projects/{project_id}/statuses/{status_id}", operation_id="renameStatus")
async def rename_status(
    project_id: UUID, status_id: UUID, body: StatusName, org: InOrg, run: Run
) -> Status:
    teams = await members.require_lead(run, org, project_id)
    async with work(run, org) as tx:
        await members.lead(tx, project_id, teams)
        return await workflow.rename(tx, project_id, status_id, body.name)


@router.delete(
    "/projects/{project_id}/statuses/{status_id}", status_code=204, operation_id="removeStatus"
)
async def remove_status(
    project_id: UUID, status_id: UUID, org: InOrg, run: Run, move_to: UUID | None = None
) -> None:
    """`move_to` is the status its tasks go to. Required when it has any."""
    teams = await members.require_lead(run, org, project_id)
    async with work(run, org) as tx:
        await members.lead(tx, project_id, teams)
        await workflow.remove(tx, project_id, status_id, move_to)


# --- custom fields ----------------------------------------------------------

FieldName = Annotated[str, Field(min_length=1, max_length=60)]
ChoiceName = Annotated[str, Field(min_length=1, max_length=100)]


class NewField(Body):
    name: FieldName
    kind: Kind
    currency: Currency | None = Field(default=None, description="For money only")
    choices: list[ChoiceName] = Field(
        default=[], max_length=fields.MOST_CHOICES, description="For a choice only"
    )

    @model_validator(mode="after")
    def _fits_kind(self) -> Self:
        if (self.currency is not None) != (self.kind == "money"):
            raise ValueError("currency goes with money, and only with money")
        if bool(self.choices) != (self.kind == "choice"):
            raise ValueError("choices go with a choice, and only with a choice")
        return self


class KeptChoice(Body):
    id: UUID | None = Field(default=None, description="Left out for a new one")
    name: ChoiceName


class FieldChange(Body):
    name: FieldName
    choices: list[KeptChoice] | None = Field(
        default=None, min_length=1, max_length=fields.MOST_CHOICES,
        description="All of them, in order. One left out goes from every task that has it",
    )  # fmt: skip


@router.post("/projects/{project_id}/fields", status_code=201, operation_id="addField")
async def add_field(
    project_id: UUID, body: NewField, org: InOrg, run: Run, once: Repeatable
) -> CustomField:
    teams = await members.require_lead(run, org, project_id)

    async def put() -> CustomField:
        await members.lead(tx, project_id, teams)
        return await fields.add(
            tx, project_id, body.name, body.kind, body.currency, body.choices
        )  # fmt: skip

    async with work(run, org) as tx:
        return await once.run(tx, body, CustomField, put)


@router.put("/projects/{project_id}/fields/{field_id}", operation_id="changeField")
async def change_field(
    project_id: UUID, field_id: UUID, body: FieldChange, org: InOrg, run: Run, version: Version
) -> CustomField:
    """Its kind and currency stay, because tasks already have values of that kind."""
    teams = await members.require_lead(run, org, project_id)
    choices = None if body.choices is None else [(c.id, c.name) for c in body.choices]
    try:
        async with work(run, org) as tx:
            await members.lead(tx, project_id, teams)
            return await fields.change(tx, project_id, field_id, version, body.name, choices)
    except Stale as e:
        raise conflict(e.current, e.version) from e


@router.delete(
    "/projects/{project_id}/fields/{field_id}", status_code=204, operation_id="removeField"
)
async def remove_field(project_id: UUID, field_id: UUID, org: InOrg, run: Run) -> None:
    """Its values go from every task too."""
    teams = await members.require_lead(run, org, project_id)
    async with work(run, org) as tx:
        await members.lead(tx, project_id, teams)
        await fields.remove(tx, project_id, field_id)


# --- status updates ---------------------------------------------------------


class NewUpdate(Body):
    health: Health
    reason: str = Field(min_length=1, max_length=2000)
    ai_run_id: UUID | None = Field(
        default=None, description="The request to AI whose draft this began with"
    )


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
        return await updates.post(
            tx, project_id, body.health, body.reason, ai_run_id=body.ai_run_id
        )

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
