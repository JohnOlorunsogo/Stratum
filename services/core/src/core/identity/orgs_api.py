"""Organizations: settings, people, invitations and domains."""

import csv
import io
from contextlib import AbstractAsyncContextManager
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field

from core.identity import joining, organizations
from core.identity.auth_api import Email, _email
from core.identity.joining import Domain, Invitation, InvitedRole, Joining, JoinRequest
from core.identity.organizations import (
    Extra,
    Member,
    MemberDetail,
    Organization,
    OrganizationDetail,
)
from core.identity.public import InOrg, OrgContext, Recently, Session
from core.identity.sessions import OrgRole, User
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
from core.kit.errors import Problem
from core.kit.limits import Rule
from core.kit.runtime import Run, Runtime

router = APIRouter(tags=["organization"])
ORG = "/v1/orgs/{org_id}"
Version = Annotated[int, Depends(if_match)]
Repeatable = Annotated[Idempotency, Depends()]
# Stops an organization being used to send unwanted mail
INVITES = Rule("invitations", 500, 24 * 3600)
MOST_ROWS = 200


def _in(run: Runtime, org: OrgContext) -> AbstractAsyncContextManager[Tx]:
    return run.db.transaction(Module.IDENTITY, org_id=org.org_id, user_id=org.user_id)


async def _admin(org: InOrg, run: Run) -> OrgContext:
    """Members learn that they may not. Guests learn nothing."""
    await run.authz.require_change(
        org.user_id, "can_administer", f"organization:{org.org_id}", visible="can_list_people"
    )
    return org


async def _admin_reads(org: InOrg, run: Run) -> OrgContext:
    await run.authz.require_read(org.user_id, "can_administer", f"organization:{org.org_id}")
    return org


Admin = Annotated[OrgContext, Depends(_admin)]
AdminReads = Annotated[OrgContext, Depends(_admin_reads)]


# --- the organization -------------------------------------------------------


class NewOrganization(Body):
    name: str = Field(min_length=1, max_length=200)


class OrganizationChange(Body):
    name: str = Field(default="", min_length=1, max_length=200)
    require_second_factor: bool = False
    max_session_secs: int | None = Field(default=None, ge=3600, le=30 * 24 * 3600)


@router.post("/v1/orgs", status_code=201, operation_id="createOrganization")
async def create_organization(body: NewOrganization, me: Session, run: Run) -> Organization:
    return await organizations.create(run.db, run.authz, name=body.name, owner=me.user.id)


@router.get(ORG, operation_id="getOrganization")
async def get_organization(org: InOrg, run: Run, response: Response) -> OrganizationDetail:
    await run.authz.require_read(org.user_id, "can_list_people", f"organization:{org.org_id}")
    async with _in(run, org) as tx:
        found = await organizations.detail(tx)
    response.headers["ETag"] = etag(found.version)
    return found


@router.patch(ORG, operation_id="changeOrganization")
async def change_organization(
    body: OrganizationChange, org: Admin, me: Recently, version: Version, run: Run,
    response: Response,
) -> OrganizationDetail:  # fmt: skip
    values = body.model_dump(include=body.model_fields_set)
    if values.get("require_second_factor") and not me.strong:
        # Otherwise the administrator would lock themself out with this very change
        raise Problem(409, "strengthen_first", "Set up a second factor for yourself first")
    async with _in(run, org) as tx:
        after = await organizations.change(tx, version, values)
        if after is None:
            now = await organizations.detail(tx)
            raise conflict(now, now.version)
    response.headers["ETag"] = etag(after.version)
    return after


# --- people -----------------------------------------------------------------


class MemberChange(Body):
    role: Literal["owner", "administrator", "member"] | None = None
    extras: list[Extra] | None = Field(default=None, max_length=3)


class NewOwner(Body):
    user_id: UUID


@router.get(f"{ORG}/members", operation_id="listMembers")
async def list_members(org: InOrg, run: Run) -> list[Member]:
    await run.authz.require_read(org.user_id, "can_list_people", f"organization:{org.org_id}")
    async with _in(run, org) as tx:
        return await organizations.members(tx)


@router.get(f"{ORG}/people", operation_id="listPeople")
async def list_people(
    org: AdminReads, run: Run, limit: Limit = 50, cursor: str | None = None
) -> Page[MemberDetail]:
    """Members with their email and how well their account is protected."""
    after = decode_cursor(cursor, (str, UUID)) if cursor else None
    async with _in(run, org) as tx:
        found = await organizations.people(tx, (after[0], after[1]) if after else None, limit + 1)
    items = found[:limit]
    more = len(found) > limit
    return Page(
        items=items,
        next_cursor=encode_cursor(items[-1].name, items[-1].user_id) if more else None,
    )


@router.patch(f"{ORG}/members/{{user_id}}", operation_id="changeMember")
async def change_member(
    user_id: UUID, body: MemberChange, org: Admin, _: Recently, version: Version, run: Run
) -> MemberDetail:
    async with _in(run, org) as tx:
        after = await organizations.change_member(
            tx, run.authz, org.role, user_id, version, body.role, body.extras
        )
        if after is None:
            now = await organizations.person(tx, user_id)
            raise conflict(now, now.version)
        return after


@router.delete(f"{ORG}/members/{{user_id}}", status_code=204, operation_id="removeMember")
async def remove_member(user_id: UUID, org: InOrg, run: Run) -> None:
    """Administrators remove others. Anyone may leave."""
    if user_id != org.user_id:
        await _admin(org, run)
    async with _in(run, org) as tx:
        await organizations.remove_member(tx, run.authz, org.role, user_id)


@router.post(f"{ORG}/ownership", status_code=204, operation_id="transferOwnership")
async def transfer_ownership(body: NewOwner, org: Admin, _: Recently, run: Run) -> None:
    async with _in(run, org) as tx:
        await organizations.transfer(tx, run.authz, body.user_id)


@router.post(f"{ORG}/members/{{user_id}}/reset", status_code=202, operation_id="resetSignIn")
async def reset_sign_in(user_id: UUID, org: Admin, _: Recently, run: Run) -> None:
    """For someone who lost every way to sign in. They confirm by email."""
    async with _in(run, org) as tx:
        await organizations.start_reset(tx, org.role, user_id)


@router.post(f"{ORG}/members/{{user_id}}/unlock", operation_id="unlockMember")
async def unlock_member(user_id: UUID, org: Admin, _: Recently, run: Run) -> MemberDetail:
    """Let someone back in whose account was reset by another organization."""
    async with _in(run, org) as tx:
        return await organizations.unlock(tx, org.role, user_id)


# --- invitations ------------------------------------------------------------


class NewInvitation(Body):
    email: Email
    role: InvitedRole = "member"


class InvitationFile(Body):
    csv: str = Field(max_length=100_000, description="Columns email and, if wanted, role")


class ImportedRow(BaseModel):
    row: int
    email: str
    # invited, or the code of the problem
    result: str


class Imported(BaseModel):
    rows: list[ImportedRow]


async def _me(run: Runtime, tx: Tx) -> User:
    row = await tx.one(
        "SELECT id, email, name, locale, time_zone FROM identity.user_account WHERE id = :id",
        id=tx.user_id,
    )
    return User.model_validate(row, from_attributes=True)


@router.get(f"{ORG}/invitations", operation_id="listInvitations")
async def list_invitations(org: AdminReads, run: Run) -> list[Invitation]:
    async with _in(run, org) as tx:
        return await joining.invitations(tx)


@router.post(f"{ORG}/invitations", status_code=201, operation_id="invite")
async def invite(body: NewInvitation, org: Admin, run: Run, once: Repeatable) -> Invitation:
    await run.limits.hit(INVITES, str(org.org_id))
    async with _in(run, org) as tx:
        return await once.run(
            tx, body, Invitation,
            lambda: _invite(run, tx, org.role, body.email, body.role),
        )  # fmt: skip


async def _invite(run: Runtime, tx: Tx, by: OrgRole, email: str, role: InvitedRole) -> Invitation:
    return await joining.invite(tx, await _me(run, tx), by, email, role)


def _read(raw: str) -> list[tuple[int, str, str]]:
    lines = [
        (n, [c.strip() for c in row])
        for n, row in enumerate(csv.reader(io.StringIO(raw.lstrip("\ufeff"))), 1)
        if any(c.strip() for c in row)
    ]
    email, role = 0, 1
    if lines and "email" in (head := [c.lower() for c in lines[0][1]]):
        email, role = head.index("email"), head.index("role") if "role" in head else -1
        lines = lines[1:]
    if not lines or len(lines) > MOST_ROWS:
        raise Problem(422, "csv_rows", f"The file needs between 1 and {MOST_ROWS} people")

    def cell(row: list[str], at: int) -> str:
        return row[at] if 0 <= at < len(row) else ""

    return [(n, cell(r, email), (cell(r, role) or "member").lower()) for n, r in lines]


@router.post(f"{ORG}/invitations/import", operation_id="importInvitations")
async def import_invitations(
    body: InvitationFile, org: Admin, run: Run, once: Repeatable
) -> Imported:
    """Good rows are invited even when others are wrong. The reply says which is which."""
    rows = _read(body.csv)
    for _ in rows:
        await run.limits.hit(INVITES, str(org.org_id))

    async def all_rows() -> Imported:
        done: list[ImportedRow] = []
        seen: set[str] = set()
        for number, email, role in rows:
            result = "invited"
            try:
                email = _email(email)
                if role not in ("administrator", "member"):
                    result = "unknown_role"
                elif email in seen:
                    result = "repeated"
                else:
                    await _invite(run, tx, org.role, email, role)  # type: ignore[arg-type]
            except ValueError:
                result = "not_an_email"
            except Problem as e:
                result = e.code
            seen.add(email)
            done.append(ImportedRow(row=number, email=email[:320], result=result))
        return Imported(rows=done)

    async with _in(run, org) as tx:
        return await once.run(tx, body, Imported, all_rows)


@router.post(f"{ORG}/invitations/{{invitation_id}}/resend", operation_id="resendInvitation")
async def resend_invitation(invitation_id: UUID, org: Admin, run: Run) -> Invitation:
    await run.limits.hit(INVITES, str(org.org_id))
    async with _in(run, org) as tx:
        return await joining.resend(tx, await _me(run, tx), invitation_id)


@router.delete(
    f"{ORG}/invitations/{{invitation_id}}", status_code=204, operation_id="withdrawInvitation"
)
async def withdraw_invitation(invitation_id: UUID, org: Admin, run: Run) -> None:
    async with _in(run, org) as tx:
        await joining.withdraw(tx, invitation_id)


# --- domains and requests to join -------------------------------------------


class NewDomain(Body):
    name: str = Field(min_length=3, max_length=254)


class DomainChange(Body):
    joining: Joining


class Decision(Body):
    approve: bool


@router.get(f"{ORG}/domains", operation_id="listDomains")
async def list_domains(org: AdminReads, run: Run) -> list[Domain]:
    async with _in(run, org) as tx:
        return await joining.domains(tx)


@router.post(f"{ORG}/domains", status_code=201, operation_id="addDomain")
async def add_domain(body: NewDomain, org: Admin, run: Run, once: Repeatable) -> Domain:
    async with _in(run, org) as tx:
        return await once.run(tx, body, Domain, lambda: joining.add_domain(tx, body.name))


@router.post(f"{ORG}/domains/{{domain_id}}/verify", operation_id="verifyDomain")
async def verify_domain(domain_id: UUID, org: Admin, run: Run) -> Domain:
    async with _in(run, org) as tx:
        name = (await joining.domain(tx, domain_id)).name
    found = await joining.has_record(name, domain_id)
    async with _in(run, org) as tx:
        return await joining.verify_domain(tx, domain_id, found)


@router.patch(f"{ORG}/domains/{{domain_id}}", operation_id="changeDomain")
async def change_domain(
    domain_id: UUID, body: DomainChange, org: Admin, _: Recently, version: Version, run: Run
) -> Domain:
    async with _in(run, org) as tx:
        after = await joining.change_domain(tx, domain_id, version, body.joining)
        if after is None:
            now = await joining.domain(tx, domain_id)
            raise conflict(now, now.version)
        return after


@router.delete(f"{ORG}/domains/{{domain_id}}", status_code=204, operation_id="removeDomain")
async def remove_domain(domain_id: UUID, org: Admin, run: Run) -> None:
    async with _in(run, org) as tx:
        await joining.remove_domain(tx, domain_id)


@router.get(f"{ORG}/join-requests", operation_id="listJoinRequests")
async def list_join_requests(org: AdminReads, run: Run) -> list[JoinRequest]:
    async with _in(run, org) as tx:
        return await joining.requests(tx)


@router.post(
    f"{ORG}/join-requests/{{request_id}}/decide", status_code=204, operation_id="decideJoinRequest"
)
async def decide_join_request(request_id: UUID, body: Decision, org: Admin, run: Run) -> None:
    async with _in(run, org) as tx:
        await joining.decide(tx, run.authz, request_id, approve=body.approve)
