from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel

from core.identity.public import (
    InOrg,
    OrgContext,
    Recently,
    names,
    roles_of,
    team_names,
    team_people,
    teams_of,
)
from core.kit.api import Body, conflict
from core.kit.errors import Problem, not_found
from core.kit.runtime import Run, Runtime
from core.work import members
from core.work.base import Repeatable, Version, work
from core.work.members import Kind, PrivateProject, Row, StaffRole

router = APIRouter()


class NewMember(Body):
    kind: Kind = "user"
    id: UUID
    role: StaffRole


class RoleChange(Body):
    role: StaffRole


class ProjectMember(Row):
    name: str


class Person(BaseModel):
    user_id: UUID
    name: str


class ProjectMembers(BaseModel):
    members: list[ProjectMember]
    # Everyone who can be given a task, with teams opened up
    people: list[Person]


class ClosedProject(PrivateProject):
    leads: list[str]


async def _view(run: Runtime, org: OrgContext, project_id: UUID) -> ProjectMembers:
    async with work(run, org) as tx:
        on = await members.rows(tx, project_id)
    users = {m.principal_id for m in on if m.principal_kind == "user"}
    teams = {m.principal_id for m in on if m.principal_kind == "team"}
    inside = await team_people(run, org.org_id, teams)
    staff = {m.principal_id for m in on if m.principal_kind == "user" and m.role != "client"}
    staff = staff.union(*inside.values())
    known = await names(run, org.org_id, users | staff)
    known |= await team_names(run, org.org_id, teams)
    return ProjectMembers(
        members=[
            ProjectMember(**m.model_dump(), name=known.get(m.principal_id, "Former member"))
            for m in on
        ],
        people=sorted(
            (Person(user_id=u, name=known[u]) for u in staff if u in known),
            key=lambda p: (p.name.lower(), p.user_id),
        ),
    )


async def _lead(run: Runtime, org: OrgContext, project_id: UUID) -> list[UUID]:
    """Only a lead may go on. Returns the lead's teams, for the second check in the change."""
    await run.authz.require_change(
        org.user_id, "can_manage", f"project:{project_id}", visible="can_view_internal"
    )
    return await teams_of(run, org.org_id, org.user_id)


@router.get("/projects/{project_id}/members", operation_id="listProjectMembers")
async def list_project_members(project_id: UUID, org: InOrg, run: Run) -> ProjectMembers:
    await run.authz.require_read(org.user_id, "can_view_internal", f"project:{project_id}")
    return await _view(run, org, project_id)


@router.post("/projects/{project_id}/members", status_code=201, operation_id="addProjectMember")
async def add_project_member(
    project_id: UUID, body: NewMember, org: InOrg, run: Run, once: Repeatable
) -> ProjectMembers:
    teams = await _lead(run, org, project_id)
    if body.kind == "user" and body.id not in await roles_of(run, org.org_id, [body.id]):
        raise Problem(422, "not_a_member", "Invite this person to the organization first")
    if body.kind == "team" and body.id not in await team_names(run, org.org_id, [body.id]):
        raise Problem(422, "unknown_team", "The organization has no such team")

    async def put() -> RoleChange:
        await members.lead(tx, project_id, teams)
        await members.add(tx, run.authz, project_id, body.id, body.role, kind=body.kind)
        return RoleChange(role=body.role)

    async with work(run, org) as tx:
        await once.run(tx, body, RoleChange, put)
    return await _view(run, org, project_id)


@router.patch("/projects/{project_id}/members/{principal_id}", operation_id="changeProjectMember")
async def change_project_member(
    project_id: UUID, principal_id: UUID, body: RoleChange, org: InOrg, run: Run, version: Version
) -> ProjectMembers:
    teams = await _lead(run, org, project_id)
    async with work(run, org) as tx:
        await members.lead(tx, project_id, teams)
        after = await members.change(tx, run.authz, project_id, principal_id, version, body.role)
        if after is None:
            now = next(
                (m for m in await members.rows(tx, project_id) if m.principal_id == principal_id),
                None,
            )
            raise conflict(now, now.version) if now else not_found()
    return await _view(run, org, project_id)


@router.delete(
    "/projects/{project_id}/members/{principal_id}", status_code=204,
    operation_id="removeProjectMember",
)  # fmt: skip
async def remove_project_member(project_id: UUID, principal_id: UUID, org: InOrg, run: Run) -> None:
    """Leads remove others. Anyone may leave."""
    if principal_id == org.user_id:
        await run.authz.require_read(org.user_id, "can_view", f"project:{project_id}")
        async with work(run, org) as tx:
            return await members.remove(tx, run.authz, project_id, principal_id)
    teams = await _lead(run, org, project_id)
    async with work(run, org) as tx:
        await members.lead(tx, project_id, teams)
        await members.remove(tx, run.authz, project_id, principal_id)


# --- private projects, for administrators -----------------------------------


async def _administrator(run: Runtime, org: OrgContext) -> None:
    await run.authz.require_read(org.user_id, "can_administer", f"organization:{org.org_id}")
    # The permission engine may lag a moment behind a lost role. The database does not.
    if org.role not in ("owner", "administrator"):
        raise not_found()


@router.get("/closed-projects", operation_id="listClosedProjects")
async def list_closed_projects(org: InOrg, run: Run) -> list[ClosedProject]:
    """Private projects the administrator is not on: their name and leads, nothing else."""
    await _administrator(run, org)
    teams = await teams_of(run, org.org_id, org.user_id)
    async with work(run, org) as tx:
        found = await members.closed_to(tx, teams)
    known = await names(run, org.org_id, {u for p in found for u in p.lead_ids})
    return [
        ClosedProject(**p.model_dump(), leads=sorted(known.get(u, "") for u in p.lead_ids))
        for p in found
    ]


@router.post(
    "/projects/{project_id}/take-access", status_code=204, operation_id="takeProjectAccess"
)
async def take_project_access(project_id: UUID, org: InOrg, _: Recently, run: Run) -> None:
    """The administrator becomes a lead. It goes on the audit log, and the leads see it."""
    await _administrator(run, org)
    async with work(run, org) as tx:
        await members.take_access(tx, run.authz, project_id)
