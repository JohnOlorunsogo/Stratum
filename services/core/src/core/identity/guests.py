"""Guests: people from a client, invited to a project and never to the organization itself.

A lead of the project invites them. What they may see there is for the work module to decide, so
all that is kept here is which project they were invited to, and by whom.
"""

from datetime import datetime, timedelta
from uuid import UUID, uuid7

from pydantic import BaseModel

from core.identity import accounts, mails, standing
from core.identity.organizations import detail, one_change_at_a_time, org_of
from core.kit import audit, events
from core.kit.db import Tx
from core.kit.errors import Problem, not_found
from core.kit.events import EventData

VALID = timedelta(days=7)


class Place(EventData):
    """`subject` is who came."""

    project_id: UUID
    invited_by: UUID


GUEST_JOINED = events.define("identity.guest.joined", "identity.events", Place)


class GuestInvitation(BaseModel):
    id: UUID
    email: str
    sent_at: datetime
    expires_at: datetime
    expired: bool
    invited_by: UUID


async def invite(tx: Tx, project_id: UUID, email: str) -> UUID | None:
    """Returns the person when they are a guest here already, who then needs no invitation."""
    assert tx.user_id is not None  # noqa: S101
    await one_change_at_a_time(tx)
    email = email.lower()
    by = await accounts.name_of(tx, tx.user_id)
    there = await tx.one(
        "SELECT m.user_id, m.role FROM identity.membership m JOIN identity.user_account u"
        " ON u.id = m.user_id WHERE m.org_id = :org AND u.email = :email AND m.ended_at IS NULL",
        org=org_of(tx), email=email,
    )  # fmt: skip
    if there and there.role != "guest":
        raise Problem(409, "works_here", "This person works here, so they cannot be a client")
    if not there and await tx.value(
        "SELECT true FROM identity.domain WHERE org_id = :org AND name = :domain"
        " AND verified_at IS NOT NULL",
        org=org_of(tx), domain=email.rpartition("@")[2],
    ):  # fmt: skip
        raise Problem(409, "own_domain", "This address is at your own domain. Someone who works"
                      " here is invited by an administrator")  # fmt: skip
    org = (await detail(tx)).name
    if there:
        found: UUID = there.user_id
        await mails.queue(
            tx, "guest_added", email, org_id=str(org_of(tx)), project_id=str(project_id), org=org,
            by=by,
        )  # fmt: skip
        return found
    row = await tx.one(
        "INSERT INTO identity.invitation (id, org_id, email, role, invited_by, expires_at)"
        " VALUES (:id, :org, :email, 'guest', :by, now() + :valid)"
        " ON CONFLICT (org_id, email) WHERE accepted_at IS NULL AND withdrawn_at IS NULL"
        " DO UPDATE SET sent_at = now(), expires_at = excluded.expires_at,"
        "   invited_by = excluded.invited_by WHERE invitation.role = 'guest' RETURNING id",
        id=uuid7(), org=org_of(tx), email=email, by=tx.user_id, valid=VALID,
    )  # fmt: skip
    if row is None:
        raise Problem(409, "invited_to_work_here", "This person is already invited to work here")
    await standing.fits(tx, guest=True, invited=True)
    await tx.run(
        "INSERT INTO identity.guest_place"
        " (org_id, invitation_id, project_id, invited_by, expires_at)"
        " VALUES (:org, :id, :p, :by, now() + :valid)"
        " ON CONFLICT (org_id, invitation_id, project_id)"
        " DO UPDATE SET invited_by = excluded.invited_by, expires_at = excluded.expires_at",
        org=org_of(tx), id=row.id, p=project_id, by=tx.user_id, valid=VALID,
    )  # fmt: skip
    await mails.queue(
        tx, "guest_invitation", email, org_id=str(org_of(tx)), invitation=str(row.id), org=org,
        by=by,
    )  # fmt: skip
    await audit.record(
        tx, "invitation.sent", target=row.id, kind="invitation", role="guest",
        project=str(project_id),
    )  # fmt: skip
    return None


async def invited_to(tx: Tx, project_id: UUID) -> list[GuestInvitation]:
    rows = await tx.all(
        "SELECT i.id, i.email, i.sent_at, g.expires_at, g.expires_at <= now() AS expired,"
        "   g.invited_by"
        " FROM identity.guest_place g JOIN identity.invitation i ON i.id = g.invitation_id"
        " WHERE g.org_id = :org AND g.project_id = :p AND i.org_id = g.org_id"
        " AND i.role = 'guest' AND i.accepted_at IS NULL AND i.withdrawn_at IS NULL"
        " ORDER BY i.email LIMIT 200",
        org=org_of(tx), p=project_id,
    )  # fmt: skip
    return [GuestInvitation.model_validate(r, from_attributes=True) for r in rows]


async def withdraw(tx: Tx, project_id: UUID, invitation_id: UUID) -> None:
    """From this project. The invitation itself ends with its last one."""
    await one_change_at_a_time(tx)
    if not await tx.run(
        "DELETE FROM identity.guest_place g USING identity.invitation i"
        " WHERE g.org_id = :org AND g.invitation_id = :id AND g.project_id = :p"
        " AND i.id = g.invitation_id AND i.role = 'guest' AND i.accepted_at IS NULL"
        " AND i.withdrawn_at IS NULL",
        org=org_of(tx), id=invitation_id, p=project_id,
    ):  # fmt: skip
        raise not_found()
    await tx.run(
        "UPDATE identity.invitation i SET withdrawn_at = now() WHERE i.id = :id AND i.org_id = :org"
        " AND NOT EXISTS (SELECT FROM identity.guest_place g"
        "   WHERE g.org_id = i.org_id AND g.invitation_id = i.id)",
        org=org_of(tx), id=invitation_id,
    )  # fmt: skip
    await audit.record(
        tx, "invitation.withdrawn", target=invitation_id, kind="invitation",
        project=str(project_id),
    )  # fmt: skip


async def welcome(tx: Tx, invitation_id: UUID) -> int:
    """Tells the work module where they may go. Only invitations from those who still belong here
    count. Returns to how many projects."""
    assert tx.user_id is not None  # noqa: S101
    places = await tx.all(
        "SELECT g.project_id, g.invited_by FROM identity.guest_place g"
        " JOIN identity.membership m ON m.org_id = g.org_id AND m.user_id = g.invited_by"
        "   AND m.ended_at IS NULL AND m.locked_at IS NULL AND m.role <> 'guest'"
        " WHERE g.org_id = :org AND g.invitation_id = :id AND g.expires_at > now()",
        org=org_of(tx), id=invitation_id,
    )  # fmt: skip
    for r in places:
        await events.emit(
            tx, GUEST_JOINED, subject=tx.user_id, key=org_of(tx),
            data=Place(version=1, project_id=r.project_id, invited_by=r.invited_by),
        )  # fmt: skip
    return len(places)


async def leaving(tx: Tx, user_id: UUID) -> None:
    """Their invitations end with them."""
    await tx.run(
        "DELETE FROM identity.guest_place g USING identity.invitation i"
        " WHERE g.org_id = :org AND g.invited_by = :who AND i.id = g.invitation_id"
        " AND i.accepted_at IS NULL",
        org=org_of(tx), who=user_id,
    )  # fmt: skip
    for row in await tx.all(
        "UPDATE identity.invitation i SET withdrawn_at = now() WHERE i.org_id = :org"
        " AND i.role = 'guest' AND i.accepted_at IS NULL AND i.withdrawn_at IS NULL"
        " AND NOT EXISTS (SELECT FROM identity.guest_place g"
        "   WHERE g.org_id = i.org_id AND g.invitation_id = i.id) RETURNING id",
        org=org_of(tx),
    ):  # fmt: skip
        await audit.record(tx, "invitation.withdrawn", target=row.id, kind="invitation")
