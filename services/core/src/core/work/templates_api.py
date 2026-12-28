"""Templates, and what a project would become as one."""

from collections.abc import Sequence
from typing import Self
from uuid import UUID

from fastapi import APIRouter
from pydantic import Field, model_validator

from core.identity.public import InOrg, OrgContext
from core.kit.api import Body, conflict
from core.kit.errors import Problem
from core.kit.runtime import Run, Runtime
from core.work import members, outline, starters, templates
from core.work.base import MANY_AT_ONCE, Repeatable, Stale, Version, work
from core.work.outline import Outline
from core.work.starters import Starter, StarterDetail
from core.work.templates import MadeFrom, Template, TemplateDetail

router = APIRouter()


class RoleName(Body):
    key: str = Field(max_length=200, description="As the outline of the project says")
    name: str = Field(min_length=1, max_length=100)


class FromProject(Body):
    project_id: UUID
    roles: list[RoleName] = Field(
        default=[], max_length=1000, description="A name for each role. The same name joins them"
    )

    @model_validator(mode="after")
    def _once_each(self) -> Self:
        if len({r.key for r in self.roles}) != len(self.roles):
            raise ValueError("name each role once")
        return self

    def names(self) -> dict[str, str]:
        return {r.key: r.name for r in self.roles}


class TemplateValues(Body):
    name: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=5000)


class NewTemplate(FromProject, TemplateValues):
    pass


class ProjectOutline(Outline):
    made_from: MadeFrom | None


async def _staff(run: Runtime, org: OrgContext) -> None:
    await run.authz.require_read(org.user_id, "can_list_people", f"organization:{org.org_id}")


async def _keeper(run: Runtime, org: OrgContext, template_id: UUID) -> None:
    """Administrators, and whoever made it."""
    await _staff(run, org)
    async with work(run, org) as tx:
        found = await templates.get(tx, template_id)
    if org.role not in ("owner", "administrator") and found.created_by != org.user_id:
        raise Problem(
            403, "not_allowed", "Ask an administrator, or the person who made this template"
        )


@router.get("/templates", operation_id="listTemplates")
async def list_templates(org: InOrg, run: Run) -> list[Template]:
    await _staff(run, org)
    async with work(run, org) as tx:
        return await templates.every(tx)


@router.get("/starters", operation_id="listStarters")
async def list_starters(org: InOrg, run: Run) -> Sequence[Starter]:
    """Plans that come with Stratum. A project is made from one with `starter`."""
    await _staff(run, org)
    return starters.every()


@router.get("/starters/{key}", operation_id="getStarter")
async def get_starter(key: str, org: InOrg, run: Run) -> StarterDetail:
    """One of them, with its tasks."""
    await _staff(run, org)
    return starters.get(key)


@router.get("/templates/{template_id}", operation_id="getTemplate")
async def get_template(template_id: UUID, org: InOrg, run: Run) -> TemplateDetail:
    await _staff(run, org)
    async with work(run, org) as tx:
        return await templates.get(tx, template_id)


@router.get("/projects/{project_id}/outline", operation_id="getProjectOutline")
async def get_project_outline(project_id: UUID, org: InOrg, run: Run) -> ProjectOutline:
    """What a template or a copy of the project would hold."""
    await run.authz.require_read(org.user_id, "can_view_internal", f"project:{project_id}")
    # Guests do not see the templates of the organization, not even by name
    staff = org.role != "guest"
    async with work(run, org) as tx:
        found = (await outline.of_project(tx, project_id)).outline()
        made_from = await templates.behind(tx, project_id) if staff else None
        return ProjectOutline(**dict(found), made_from=made_from)


@router.post(
    "/templates", status_code=201, operation_id="createTemplate", dependencies=MANY_AT_ONCE
)
async def create_template(
    body: NewTemplate, org: InOrg, run: Run, once: Repeatable
) -> TemplateDetail:
    """Everyone in the organization except guests can read what is in it, so a lead decides."""
    await _staff(run, org)
    teams = await members.require_lead(run, org, body.project_id)

    async def put() -> TemplateDetail:
        await members.lead(tx, body.project_id, teams, archived_too=True)
        found = await outline.of_project(tx, body.project_id)
        return await templates.add(
            tx, body.name, body.description, outline.with_roles(found, body.names())
        )

    async with work(run, org) as tx:
        return await once.run(tx, body, TemplateDetail, put)


@router.post(
    "/templates/{template_id}/versions", status_code=201, operation_id="saveTemplateVersion",
    dependencies=MANY_AT_ONCE,
)  # fmt: skip
async def save_template_version(
    template_id: UUID, body: FromProject, org: InOrg, run: Run, once: Repeatable
) -> TemplateDetail:
    await _keeper(run, org, template_id)
    teams = await members.require_lead(run, org, body.project_id)

    async def put() -> TemplateDetail:
        await members.lead(tx, body.project_id, teams, archived_too=True)
        found = await outline.of_project(tx, body.project_id)
        return await templates.add_version(
            tx, template_id, outline.with_roles(found, body.names())
        )  # fmt: skip

    async with work(run, org) as tx:
        return await once.run(tx, body, TemplateDetail, put)


@router.put("/templates/{template_id}", operation_id="changeTemplate")
async def change_template(
    template_id: UUID, body: TemplateValues, org: InOrg, run: Run, version: Version
) -> TemplateDetail:
    await _keeper(run, org, template_id)
    try:
        async with work(run, org) as tx:
            return await templates.change(tx, template_id, version, body.name, body.description)
    except Stale as e:
        raise conflict(e.current, e.version) from e


@router.delete("/templates/{template_id}", status_code=204, operation_id="removeTemplate")
async def remove_template(template_id: UUID, org: InOrg, run: Run) -> None:
    await _keeper(run, org, template_id)
    async with work(run, org) as tx:
        await templates.remove(tx, template_id)
