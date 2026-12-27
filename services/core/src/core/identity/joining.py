"""Ways into an organization: an invitation, or an email address at its domain."""

import asyncio
import re
from datetime import datetime
from typing import Literal
from uuid import UUID, uuid7

import dns.asyncresolver
import dns.exception
import dns.resolver
from pydantic import BaseModel
from sqlalchemy.exc import IntegrityError

from core.identity import accounts, guests, mails, standing
from core.identity.guests import VALID
from core.identity.lists import words
from core.identity.organizations import (
    ADMINS,
    add_member,
    administer,
    detail,
    one_change_at_a_time,
    org_of,
)
from core.identity.sessions import User
from core.kit import audit
from core.kit.authz import Authz
from core.kit.db import Database, Module, Tx
from core.kit.errors import Problem, not_found
from core.kit.keys import keys

InvitedRole = Literal["owner", "administrator", "member"]
Joining = Literal["off", "request", "automatic"]

# Anyone can have an address here, so holding the domain proves nothing about them
_PUBLIC = words("public_domains.txt")
_DOMAIN = re.compile(
    r"^(?=.{4,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]([a-z0-9-]*[a-z0-9])$"
)


class Invitation(BaseModel):
    id: UUID
    email: str
    # Guests are invited by a lead, to a project
    role: InvitedRole | Literal["guest"]
    sent_at: datetime
    expires_at: datetime
    expired: bool


class Offer(BaseModel):
    """An organization someone may join."""

    org_id: UUID
    name: str
    how: Literal["invitation", "automatic", "request", "requested"]
    invitation_id: UUID | None = None


class Domain(BaseModel):
    id: UUID
    name: str
    joining: Joining
    verified: bool
    failing_since: datetime | None
    record_name: str
    record_value: str
    version: int


class JoinRequest(BaseModel):
    id: UUID
    user_id: UUID
    name: str
    email: str
    created_at: datetime


# --- invitations ------------------------------------------------------------


async def _may_invite(tx: Tx, role: InvitedRole | Literal["guest"]) -> None:
    if await administer(tx) != "owner" and role == "owner":
        raise Problem(403, "owners_only", "Only an owner can invite an owner")


async def invite(tx: Tx, by: User, email: str, role: InvitedRole) -> Invitation:
    await _may_invite(tx, role)
    email = email.lower()
    if await tx.value(
        "SELECT EXISTS (SELECT FROM identity.membership m JOIN identity.user_account u"
        " ON u.id = m.user_id WHERE m.org_id = :org AND u.email = :email AND m.ended_at IS NULL)",
        org=org_of(tx), email=email,
    ):  # fmt: skip
        raise Problem(409, "already_member", "This person is already a member")
    # Inviting again renews the invitation, with the role chosen now
    row = await tx.one(
        "INSERT INTO identity.invitation (id, org_id, email, role, invited_by, expires_at)"
        " VALUES (:id, :org, :email, :role, :by, now() + :valid)"
        " ON CONFLICT (org_id, email) WHERE accepted_at IS NULL AND withdrawn_at IS NULL"
        " DO UPDATE SET role = excluded.role, invited_by = excluded.invited_by, sent_at = now(),"
        "   expires_at = excluded.expires_at RETURNING id",
        id=uuid7(), org=org_of(tx), email=email, role=role, by=by.id, valid=VALID,
    )  # fmt: skip
    assert row is not None  # noqa: S101
    # If a lead had invited them as a client, that is over: they come to work here
    await tx.run(
        "DELETE FROM identity.guest_place WHERE org_id = :org AND invitation_id = :id",
        org=org_of(tx), id=row.id,
    )  # fmt: skip
    await standing.fits(tx, guest=False, invited=True)
    await _send(tx, by, row.id, email, role)
    await audit.record(tx, "invitation.sent", target=row.id, kind="invitation", role=role)
    return await _invitation(tx, row.id)


async def _send(tx: Tx, by: User, invitation_id: UUID, email: str, role: str) -> None:
    await mails.queue(
        tx, "guest_invitation" if role == "guest" else "invitation", email,
        org_id=str(org_of(tx)), invitation=str(invitation_id), org=(await detail(tx)).name,
        by=by.name,
    )  # fmt: skip


_INVITATION = (
    "SELECT id, email, role, sent_at, expires_at, expires_at <= now() AS expired"
    " FROM identity.invitation WHERE org_id = :org AND accepted_at IS NULL"
    " AND withdrawn_at IS NULL"
)


async def _invitation(tx: Tx, invitation_id: UUID) -> Invitation:
    row = await tx.one(_INVITATION + " AND id = :id FOR UPDATE", org=org_of(tx), id=invitation_id)
    if row is None:
        raise not_found()
    return Invitation.model_validate(row, from_attributes=True)


async def invitations(tx: Tx) -> list[Invitation]:
    rows = await tx.all(_INVITATION + " ORDER BY id DESC LIMIT 500", org=org_of(tx))
    return [Invitation.model_validate(r, from_attributes=True) for r in rows]


async def resend(tx: Tx, by: User, invitation_id: UUID) -> Invitation:
    found = await _invitation(tx, invitation_id)
    await _may_invite(tx, found.role)
    await tx.run(
        "UPDATE identity.invitation SET sent_at = now(), expires_at = now() + :valid,"
        " invited_by = :by WHERE id = :id",
        valid=VALID, by=by.id, id=invitation_id,
    )  # fmt: skip
    await tx.run(
        "UPDATE identity.guest_place SET expires_at = now() + :valid"
        " WHERE org_id = :org AND invitation_id = :id",
        valid=VALID, org=org_of(tx), id=invitation_id,
    )  # fmt: skip
    await standing.fits(tx, guest=found.role == "guest", invited=True)
    await _send(tx, by, invitation_id, found.email, found.role)
    await audit.record(
        tx, "invitation.sent", target=invitation_id, kind="invitation", role=found.role
    )
    return await _invitation(tx, invitation_id)


async def withdraw(tx: Tx, invitation_id: UUID) -> None:
    await _invitation(tx, invitation_id)
    await tx.run(
        "UPDATE identity.invitation SET withdrawn_at = now() WHERE id = :id", id=invitation_id
    )
    await audit.record(tx, "invitation.withdrawn", target=invitation_id, kind="invitation")


class OpenInvitation(BaseModel):
    org_id: UUID
    id: UUID
    organization: str
    email: str


async def read_invitation(db: Database, token: str) -> OpenInvitation | None:
    """What an emailed link stands for, while it still works."""
    ids = keys().read_link("invitation", token, 2)
    if ids is None:
        return None
    async with db.transaction(Module.IDENTITY, org_id=ids[0]) as tx:
        row = await tx.one(
            "SELECT i.org_id, i.id, o.name AS organization, i.email FROM identity.invitation i"
            " JOIN identity.organization o ON o.id = i.org_id AND o.status = 'active'"
            " WHERE i.id = :id AND i.accepted_at IS NULL AND i.withdrawn_at IS NULL"
            " AND i.expires_at > now()",
            id=ids[1],
        )
    return OpenInvitation.model_validate(row, from_attributes=True) if row else None


async def accept(tx: Tx, authz: Authz, org_id: UUID, invitation_id: UUID) -> None:
    """`tx` acts as the person joining. The invitation must be for their own address."""
    assert tx.user_id is not None  # noqa: S101
    email = await accounts.email_of(tx, tx.user_id)
    async with tx.within(org_id):
        await one_change_at_a_time(tx)
        if await tx.run(
            "UPDATE identity.invitation SET accepted_at = now() WHERE id = :id AND org_id = :org"
            " AND role = 'guest' AND email = :email AND accepted_at IS NULL"
            " AND withdrawn_at IS NULL AND expires_at > now()",
            id=invitation_id, org=org_id, email=email,
        ):  # fmt: skip
            # Whoever sent each part of it must still belong here
            if not await guests.welcome(tx, invitation_id):
                raise not_found()
            await add_member(tx, authz, tx.user_id, "guest", [], how="invitation")
            return
        # Whoever sent it must still be allowed to
        row = await tx.one(
            "UPDATE identity.invitation i SET accepted_at = now() FROM identity.membership m"
            " WHERE i.id = :id AND i.org_id = :org"
            " AND i.email = :email AND i.accepted_at IS NULL AND i.withdrawn_at IS NULL"
            " AND i.expires_at > now() AND m.org_id = i.org_id AND m.user_id = i.invited_by"
            " AND m.ended_at IS NULL AND m.locked_at IS NULL AND m.role = ANY(:admins)"
            " AND (i.role <> 'owner' OR m.role = 'owner') RETURNING i.role",
            id=invitation_id, org=org_id, email=email, admins=list(ADMINS),
        )  # fmt: skip
        if row is None:
            raise not_found()
        await add_member(tx, authz, tx.user_id, row.role, [], how="invitation")


# --- what someone may join --------------------------------------------------


async def offers(tx: Tx) -> list[Offer]:
    """`tx` acts as the person, outside any organization. Row security shows only what is
    offered to them."""
    rows = await tx.all(
        "SELECT o.id AS org_id, o.name, 'invitation' AS how, i.id AS invitation_id,"
        "   i.role = 'guest' AS as_guest"
        " FROM identity.invitation i JOIN identity.organization o ON o.id = i.org_id"
        " WHERE i.accepted_at IS NULL AND i.withdrawn_at IS NULL AND i.expires_at > now()"
        " AND i.email = (SELECT email FROM identity.user_account WHERE id = :user)"
        " UNION ALL "
        "SELECT o.id, o.name, CASE WHEN r.id IS NULL THEN d.joining ELSE 'requested' END, NULL,"
        "   false"
        " FROM identity.domain d JOIN identity.organization o ON o.id = d.org_id"
        " LEFT JOIN identity.join_request r"
        "   ON r.org_id = o.id AND r.user_id = :user AND r.decided_at IS NULL"
        " WHERE d.verified_at IS NOT NULL AND d.joining <> 'off'"
        " ORDER BY 2, 3",
        user=tx.user_id,
    )
    member_of = {
        r.org_id
        for r in await tx.all(
            "SELECT org_id FROM identity.membership WHERE user_id = :user AND ended_at IS NULL",
            user=tx.user_id,
        )
    }
    found: dict[UUID, Offer] = {}
    for r in rows:
        if r.org_id in member_of:
            continue
        was = found.get(r.org_id)
        # Whoever may simply join to work there does not become a guest of it instead
        if was is None or (r.how == "invitation" and not (r.as_guest and was.how == "automatic")):
            found[r.org_id] = Offer.model_validate(r, from_attributes=True)
    return list(found.values())


async def join(tx: Tx, authz: Authz, org_id: UUID) -> Offer | None:
    """Take up an offer. Returns the offer while an administrator still has to decide."""
    assert tx.user_id is not None  # noqa: S101
    offer = next((o for o in await offers(tx) if o.org_id == org_id), None)
    if offer is None:
        raise not_found()
    if offer.how == "invitation" and offer.invitation_id:
        await accept(tx, authz, org_id, offer.invitation_id)
        return None
    async with tx.within(org_id):
        await one_change_at_a_time(tx)
        # Someone an administrator removed does not walk back in through the domain
        removed = await tx.value(
            "SELECT EXISTS (SELECT FROM identity.membership"
            " WHERE org_id = :org AND user_id = :user AND ended_at IS NOT NULL)",
            org=org_id, user=tx.user_id,
        )  # fmt: skip
        if offer.how == "automatic" and not removed:
            await add_member(tx, authz, tx.user_id, "member", [], how="domain")
            return None
        if offer.how != "requested":
            asked = await tx.run(
                "INSERT INTO identity.join_request (id, org_id, user_id) VALUES (:id, :org, :user)"
                " ON CONFLICT DO NOTHING",
                id=uuid7(), org=org_id, user=tx.user_id,
            )  # fmt: skip
            if asked:
                await audit.record(tx, "join.requested", target=tx.user_id)
    return offer.model_copy(update={"how": "requested"})


async def join_automatically(tx: Tx, authz: Authz) -> None:
    """For a new account: every organization that lets its domain in without asking."""
    for offer in await offers(tx):
        if offer.how == "automatic" and await _room(tx, offer.org_id):
            await join(tx, authz, offer.org_id)


async def _room(tx: Tx, org_id: UUID) -> bool:
    """A full organization must not stand in the way of an account. It stays on offer."""
    async with tx.within(org_id):
        await one_change_at_a_time(tx)
        now = await standing.of(tx)
        people, _ = await standing.count(tx)
    most = now.most("people", people)
    return not now.over and (most is None or people < most)


async def requests(tx: Tx) -> list[JoinRequest]:
    rows = await tx.all(
        "SELECT r.id, r.user_id, u.name, u.email, r.created_at FROM identity.join_request r"
        " JOIN identity.user_account u ON u.id = r.user_id"
        " WHERE r.org_id = :org AND r.decided_at IS NULL ORDER BY r.id LIMIT 500",
        org=org_of(tx),
    )
    return [JoinRequest.model_validate(r, from_attributes=True) for r in rows]


async def decide(tx: Tx, authz: Authz, request_id: UUID, *, approve: bool) -> None:
    await administer(tx)
    row = await tx.one(
        "UPDATE identity.join_request SET decided_at = now(), decided_by = :by, approved = :ok"
        " WHERE id = :id AND org_id = :org AND decided_at IS NULL RETURNING user_id",
        by=tx.user_id, ok=approve, id=request_id, org=org_of(tx),
    )  # fmt: skip
    if row is None:
        raise not_found()
    await audit.record(tx, "join.approved" if approve else "join.refused", target=row.user_id)
    if approve:
        await add_member(tx, authz, row.user_id, "member", [], how="request")
        email = await accounts.email_of(tx, row.user_id)
        await mails.queue(tx, "join_approved", email, org=(await detail(tx)).name)


# --- domains ----------------------------------------------------------------


def _value(domain_id: UUID) -> str:
    # Made from the key, so knowing the domain's id is not enough to prepare a record
    return "stratum-verification=" + keys().digest("domain", str(domain_id)).hex()[:40]


def _values(domain_id: UUID) -> set[str]:
    return {
        "stratum-verification=" + d.hex()[:40] for d in keys().digests("domain", str(domain_id))
    }


_DOMAINS = (
    "SELECT id, name, joining, verified_at IS NOT NULL AS verified, failing_since, version"
    " FROM identity.domain WHERE org_id = :org"
)


def _domain(row: object) -> Domain:
    r = {k: getattr(row, k) for k in ("id", "name", "joining", "verified", "failing_since",
                                      "version")}  # fmt: skip
    return Domain(**r, record_name=f"_stratum.{r['name']}", record_value=_value(r["id"]))


async def domains(tx: Tx) -> list[Domain]:
    return [_domain(r) for r in await tx.all(_DOMAINS + " ORDER BY name", org=org_of(tx))]


async def domain(tx: Tx, domain_id: UUID) -> Domain:
    row = await tx.one(_DOMAINS + " AND id = :id FOR UPDATE", org=org_of(tx), id=domain_id)
    if row is None:
        raise not_found()
    return _domain(row)


async def add_domain(tx: Tx, name: str) -> Domain:
    name = name.lower().strip().rstrip(".")
    if not _DOMAIN.match(name):
        raise Problem(422, "not_a_domain", "Write a domain such as example.com")
    if name in _PUBLIC:
        raise Problem(422, "public_domain", "Anyone can have an address there, so it cannot be"
                      " yours alone")  # fmt: skip
    domain_id = uuid7()
    try:
        await tx.run(
            "INSERT INTO identity.domain (id, org_id, name) VALUES (:id, :org, :name)",
            id=domain_id, org=org_of(tx), name=name,
        )  # fmt: skip
    except IntegrityError as e:
        raise Problem(409, "domain_exists", "This domain is already on the list") from e
    await audit.record(tx, "domain.added", target=domain_id, kind="domain")
    return await domain(tx, domain_id)


async def has_record(name: str, domain_id: UUID) -> bool | None:
    """None when the question could not be answered."""
    resolver = dns.asyncresolver.Resolver()
    resolver.lifetime = 5
    try:
        answer = await resolver.resolve(f"_stratum.{name}", "TXT")
    except dns.resolver.NXDOMAIN, dns.resolver.NoAnswer:
        return False
    except dns.exception.DNSException, OSError:
        return None
    found = {b"".join(r.strings).decode(errors="replace").strip() for r in answer}
    return bool(found & _values(domain_id))


async def verify_domain(tx: Tx, domain_id: UUID, found: bool | None) -> Domain:
    now = await domain(tx, domain_id)
    if now.verified:
        return now
    if not found:
        raise Problem(409, "record_missing", "The DNS record is not there yet. It can take an hour"
                      " to appear")  # fmt: skip
    try:
        await tx.run(
            "UPDATE identity.domain SET verified_at = now(), checked_at = now(),"
            " version = version + 1 WHERE id = :id",
            id=domain_id,
        )
    except IntegrityError as e:
        raise Problem(409, "domain_taken", "Another organization has already verified this"
                      " domain") from e  # fmt: skip
    await audit.record(tx, "domain.verified", target=domain_id, kind="domain")
    return await domain(tx, domain_id)


async def change_domain(tx: Tx, domain_id: UUID, version: int, joining: Joining) -> Domain | None:
    now = await domain(tx, domain_id)
    if now.version != version:
        return None
    if joining != "off" and not now.verified:
        raise Problem(409, "not_verified", "Verify the domain first")
    if joining != now.joining:
        await tx.run(
            "UPDATE identity.domain SET joining = :j, version = version + 1 WHERE id = :id",
            j=joining, id=domain_id,
        )  # fmt: skip
        await audit.record(tx, "domain.changed", target=domain_id, kind="domain", joining=joining)
    return await domain(tx, domain_id)


async def remove_domain(tx: Tx, domain_id: UUID) -> None:
    going = await domain(tx, domain_id)
    others = [d for d in await domains(tx) if d.verified and d.id != domain_id]
    if (
        going.verified
        and not others
        and await tx.value("SELECT true FROM identity.sso WHERE org_id = :org", org=org_of(tx))
    ):
        raise Problem(409, "sso_needs_domain", "Single sign-on needs it. Remove that first")
    await tx.run("DELETE FROM identity.domain WHERE id = :id", id=domain_id)
    await audit.record(tx, "domain.removed", target=domain_id, kind="domain")


async def recheck_domain(db: Database, org_id: UUID, domain_id: UUID, name: str) -> None:
    """Weekly. A missing record is reported first, and ends the proof 7 days later."""
    found = await has_record(name, domain_id)
    async with db.transaction(Module.IDENTITY, org_id=org_id) as tx:
        row = await tx.one(
            "SELECT failing_since, failing_since < now() - interval '7 days' AS too_long"
            " FROM identity.domain WHERE id = :id AND verified_at IS NOT NULL FOR UPDATE",
            id=domain_id,
        )
        if row is None or found is None:
            return  # No answer proves nothing. Tried again on the next round
        if found:
            await tx.run(
                "UPDATE identity.domain SET checked_at = now(), failing_since = NULL"
                " WHERE id = :id",
                id=domain_id,
            )
        elif row.failing_since is None:
            await tx.run(
                "UPDATE identity.domain SET checked_at = now(), failing_since = now()"
                " WHERE id = :id",
                id=domain_id,
            )
            org = await detail(tx)
            for admin in await tx.all(
                "SELECT u.email FROM identity.membership m JOIN identity.user_account u"
                " ON u.id = m.user_id WHERE m.org_id = :org AND m.ended_at IS NULL"
                " AND m.role IN ('owner', 'administrator')",
                org=org_id,
            ):
                await mails.queue(tx, "domain_failing", admin.email, org=org.name, domain=name)
        elif row.too_long:
            await tx.run(
                "UPDATE identity.domain SET checked_at = now(), failing_since = NULL,"
                " verified_at = NULL, joining = 'off', version = version + 1 WHERE id = :id",
                id=domain_id,
            )
            await audit.record(tx, "domain.failed", target=domain_id, kind="domain")
        else:
            await tx.run(
                "UPDATE identity.domain SET checked_at = now() WHERE id = :id", id=domain_id
            )


async def recheck_domains(db: Database, due: list[tuple[UUID, UUID, str]]) -> None:
    for start in range(0, len(due), 20):
        await asyncio.gather(
            *(recheck_domain(db, org, d, name) for org, d, name in due[start : start + 20])
        )
