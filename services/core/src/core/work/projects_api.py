import asyncio
from uuid import UUID

from fastapi import APIRouter
from pydantic import Field

from core.identity.public import InOrg, OrgContext, teams_of
from core.kit.api import Body, Limit, Page, decode_cursor, encode_cursor
from core.kit.errors import Problem, not_found
from core.kit.runtime import Run, Runtime
from core.work import projects
from core.work.base import Repeatable, work
from core.work.projects import Project, ProjectDetail, Visibility

router = APIRouter()


class NewProject(Body):
    name: str = Field(min_length=1, max_length=200)
    code: str = Field(pattern=r"^[A-Z][A-Z0-9]{1,9}$", description="Prefix for task numbers")
    visibility: Visibility = "private"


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
                lead=org.user_id,
            ),
        )  # fmt: skip


@router.get("/projects", operation_id="listProjects")
async def list_projects(
    org: InOrg, run: Run, limit: Limit = 50, cursor: str | None = None
) -> Page[Project]:
    start = decode_cursor(cursor, (str, UUID)) if cursor else None
    after = (start[0], start[1]) if start else None
    teams = await teams_of(run, org.org_id, org.user_id)
    items: list[Project] = []
    while True:
        async with work(run, org) as tx:
            found = await projects.candidates(
                tx, teams=teams, open_too=org.role != "guest", after=after, limit=limit + 1
            )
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


@router.get("/projects/{project_id}", operation_id="getProject")
async def get_project(project_id: UUID, org: InOrg, run: Run) -> ProjectView:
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
