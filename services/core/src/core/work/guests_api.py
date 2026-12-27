"""Clients on a project: who they are, and inviting them. A lead decides."""

import asyncio
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel

from core.identity.public import (
    Email,
    GuestInvitation,
    InOrg,
    OrgContext,
    guest_addresses,
    guest_invitations,
    invite_guest,
    members_by_email,
    names,
    roles_of,
    teams_of,
    withdraw_guest,
)
from core.kit.api import Body
from core.kit.errors import not_found
from core.kit.runtime import Run, Runtime
from core.work import clients, members, projects
from core.work.base import work

router = APIRouter()


class NewClient(Body):
    email: Email


class ClientPerson(BaseModel):
    user_id: UUID
    name: str
    # Whoever signs a decision here chose that name. The address is what the lead invited
    email: str
    version: int


class Suggested(BaseModel):
    """A contact of the project's client who is not on the project."""

    name: str
    email: str


class ProjectClients(BaseModel):
    people: list[ClientPerson]
    invitations: list[GuestInvitation]
    suggested: list[Suggested]


async def _view(run: Runtime, org: OrgContext, project_id: UUID) -> ProjectClients:
    async with work(run, org) as tx:
        project = await projects.get(tx, project_id)
        if project is None:
            raise not_found()
        on = [m for m in await members.rows(tx, project_id) if m.role == "client"]
        client = await clients.get(tx, project.client_id) if project.client_id else None
    contacts = {c.email.lower(): c.name for c in client.contacts if c.email} if client else {}
    known, addresses, invited, accounts = await asyncio.gather(
        names(run, org.org_id, {m.principal_id for m in on}),
        guest_addresses(run, org.org_id, {m.principal_id for m in on}),
        guest_invitations(run, org.org_id, project_id),
        members_by_email(run, org.org_id, contacts),
    )
    by = {i.invited_by for i in invited}
    teams = dict(
        zip(by, await asyncio.gather(*(teams_of(run, org.org_id, p) for p in by)), strict=True)
    )
    async with work(run, org) as tx:
        lead = {p for p in by if await members.leads(tx, project_id, p, teams[p])}
    # Nobody comes in through someone who leads this no more. Another lead can invite them again
    invited = [
        i.model_copy(update={"expired": i.expired or i.invited_by not in lead}) for i in invited
    ]
    there = {m.principal_id for m in on}
    taken = {i.email for i in invited} | {e for e, person in accounts.items() if person in there}
    return ProjectClients(
        people=sorted(
            (
                ClientPerson(
                    user_id=m.principal_id, name=known.get(m.principal_id, "Former guest"),
                    email=addresses.get(m.principal_id, ""), version=m.version,
                )
                for m in on
            ),
            key=lambda p: (p.name.lower(), p.user_id),
        ),
        invitations=invited,
        suggested=[Suggested(name=n, email=e) for e, n in contacts.items() if e not in taken],
    )  # fmt: skip


@router.get("/projects/{project_id}/clients", operation_id="listProjectClients")
async def list_project_clients(project_id: UUID, org: InOrg, run: Run) -> ProjectClients:
    await run.authz.require_read(org.user_id, "can_view_internal", f"project:{project_id}")
    return await _view(run, org, project_id)


@router.post("/projects/{project_id}/clients", operation_id="inviteClient")
async def invite_client(project_id: UUID, body: NewClient, org: InOrg, run: Run) -> ProjectClients:
    """By email. Inviting again writes again. Someone who is a guest here already is on the project
    at once."""
    teams = await members.require_lead(run, org, project_id)
    async with work(run, org) as tx:
        await members.lead(tx, project_id, teams)
    person = await invite_guest(run, org, project_id, body.email)
    if person:
        async with work(run, org) as tx:
            await members.lead(tx, project_id, teams)
            if not any(m.principal_id == person for m in await members.rows(tx, project_id)):
                await members.add(tx, run.authz, project_id, person, "client")
                # Removed in this very moment: their roles were ended before this one was there
                if (await roles_of(run, org.org_id, [person])).get(person) != "guest":
                    raise not_found()
    return await _view(run, org, project_id)


@router.delete(
    "/projects/{project_id}/clients/invitations/{invitation_id}", status_code=204,
    operation_id="withdrawClientInvitation",
)  # fmt: skip
async def withdraw_client_invitation(
    project_id: UUID, invitation_id: UUID, org: InOrg, run: Run
) -> None:
    await members.require_lead(run, org, project_id)
    await withdraw_guest(run, org, project_id, invitation_id)
