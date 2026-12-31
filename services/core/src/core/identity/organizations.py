"""Organizations, who belongs to them, and in which role."""

from datetime import datetime
from typing import Any, Literal
from uuid import UUID, uuid7

from pydantic import BaseModel

from core.identity import accounts, flows, mails, standing
from core.identity.lists import words
from core.identity.sessions import Need, OrgRole, SignedIn, end_keys, need_of
from core.kit import audit, events
from core.kit.authz import Authz, Grant
from core.kit.caller import current_caller
from core.kit.db import Database, Module, Tx
from core.kit.errors import Problem, not_found
from core.kit.events import Envelope, EventData, Reader
from core.kit.plans import Standing

Extra = Literal["finance", "billing", "auditor"]
HoldReason = Literal["disposable_email", "many_from_person", "many_from_network"]

ORG_CREATED = events.define("identity.organization.created", "identity.events", EventData)
ORG_CHANGED = events.define("identity.organization.changed", "identity.events", EventData)
MEMBER_ADDED = events.define("identity.membership.added", "identity.events", EventData)
MEMBER_CHANGED = events.define("identity.membership.changed", "identity.events", EventData)


class MemberEnded(EventData):
    # Who takes over their open work
    successor_id: UUID | None = None


MEMBER_ENDED = events.define("identity.membership.ended", "identity.events", MemberEnded)

# Addresses made to be thrown away. A short list of the best known; a new one only means that
# nobody looks at the organization first.
_DISPOSABLE = words("disposable_domains.txt")
ADMINS: tuple[OrgRole, ...] = ("owner", "administrator")
_PER_PERSON, _PER_NETWORK = 3, 5  # in 24 hours


class Organization(BaseModel):
    id: UUID
    name: str
    role: OrgRole
    extras: list[Extra]
    # Its own system can be used to get in
    single_sign_on: bool = False
    need: Need | None = None
    members_create_projects: bool = True
    # Nothing can be changed any more, because the trial or the subscription is over
    read_only: bool = False
    # When that will be, once it is near
    ends_at: datetime | None = None
    # When everything is deleted, after an owner closed it
    closes_at: datetime | None = None
    # Whether they can ask something of AI there. If not, screens say nothing of it
    ai: bool = False


class OrganizationDetail(BaseModel):
    id: UUID
    name: str
    require_second_factor: bool
    max_session_secs: int | None
    members_create_projects: bool
    version: int


class Member(BaseModel):
    user_id: UUID
    name: str
    role: OrgRole


class MemberDetail(Member):
    email: str
    extras: list[Extra]
    strong: bool
    locked: bool
    joined_at: datetime
    version: int


def org_of(tx: Tx) -> UUID:
    assert tx.org_id is not None  # noqa: S101
    return tx.org_id


# --- organizations ----------------------------------------------------------


def _near(r: Any) -> datetime | None:
    s = Standing.of(r)
    return s.ends_at if s.ending else None


async def of_person(db: Database, signed_in: SignedIn) -> list[Organization]:
    async with db.transaction(Module.IDENTITY, org_id=None, user_id=signed_in.user.id) as tx:
        rows = await tx.all(
            "SELECT o.id, o.name, o.status, m.role, m.extras, m.locked_at, o.require_second_factor,"
            "       o.sso_since, o.require_sso, o.max_session_secs, o.members_create_projects,"
            "       o.plan, o.ends_at, o.agreed, o.closes_at"
            " FROM identity.membership m JOIN identity.organization o ON o.id = m.org_id"
            " WHERE m.user_id = :user AND m.ended_at IS NULL AND o.status <> 'closed'"
            " ORDER BY o.name, o.id",
            user=signed_in.user.id,
        )
    return [
        Organization(
            id=r.id, name=r.name, role=r.role, extras=r.extras,
            members_create_projects=r.members_create_projects,
            read_only=Standing.of(r).over, ends_at=None if r.role == "guest" else _near(r),
            single_sign_on=r.sso_since is not None and r.role in ("administrator", "member"),
            need=need_of(r.id, r, signed_in), closes_at=r.closes_at,
        )
        for r in rows
    ]  # fmt: skip


async def _why_hold(tx: Tx, owner: UUID) -> HoldReason | None:
    domain = (await accounts.email_of(tx, owner)).rpartition("@")[2]
    if domain in _DISPOSABLE:
        return "disposable_email"
    # Counted by a function that sees every organization but returns only numbers
    counts = await tx.one(
        "SELECT * FROM identity.recent_organizations(:owner, :network)",
        owner=owner, network=current_caller.get().network,
    )  # fmt: skip
    assert counts is not None  # noqa: S101
    if counts.by_person >= _PER_PERSON:
        return "many_from_person"
    if counts.by_network >= _PER_NETWORK:
        return "many_from_network"
    return None


async def create(
    db: Database, authz: Authz, *, name: str, owner: UUID, check: bool = True
) -> Organization:
    org_id = uuid7()
    async with db.transaction(Module.IDENTITY, org_id=org_id, user_id=owner) as tx:
        # One at a time for each person, so the count below is right
        await tx.run("SELECT FROM identity.user_account WHERE id = :id FOR UPDATE", id=owner)
        hold = await _why_hold(tx, owner) if check else None
        await tx.run(
            "INSERT INTO identity.organization"
            " (id, name, status, held_reason, created_by, created_from)"
            " VALUES (:id, :name, :status, :reason, :owner, :network)",
            id=org_id, name=name, status="held" if hold else "active", reason=hold, owner=owner,
            network=current_caller.get().network if check else None,
        )  # fmt: skip
        await events.emit(tx, ORG_CREATED, subject=org_id, key=org_id, data=EventData(version=1))
        await audit.record(
            tx, "organization.created", target=org_id, kind="organization", held=hold
        )
        # Someone must be able to read the audit log from the first day
        await add_member(tx, authz, owner, "owner", ["auditor"])
    return Organization(
        id=org_id, name=name, role="owner", extras=["auditor"], need="held" if hold else None
    )


async def detail(tx: Tx) -> OrganizationDetail:
    row = await tx.one(
        "SELECT id, name, require_second_factor, max_session_secs, members_create_projects,"
        " version"
        " FROM identity.organization WHERE id = :org",
        org=org_of(tx),
    )
    if row is None:
        raise not_found()
    return OrganizationDetail.model_validate(row, from_attributes=True)


async def change(tx: Tx, version: int, values: dict[str, object]) -> OrganizationDetail | None:
    """None when someone else changed it first."""
    await administer(tx)
    now = await detail(tx)
    if now.version != version:
        return None
    changed = sorted(k for k, v in values.items() if getattr(now, k) != v)
    if not changed:
        return now
    after = now.model_copy(update={**values, "version": version + 1})
    await tx.run(
        "UPDATE identity.organization SET name = :name, version = :version,"
        " require_second_factor = :strong, max_session_secs = :longest,"
        " members_create_projects = :creates WHERE id = :org",
        name=after.name, version=after.version, strong=after.require_second_factor,
        longest=after.max_session_secs, creates=after.members_create_projects, org=org_of(tx),
    )  # fmt: skip
    await events.emit(
        tx, ORG_CHANGED, subject=org_of(tx), key=org_of(tx),
        data=EventData(version=after.version, changed=changed),
    )  # fmt: skip
    facts = {k: str(getattr(after, k)).lower() for k in changed if k != "name"}
    await audit.record(
        tx, "organization.changed", target=org_of(tx), kind="organization",
        changed=",".join(changed), **facts,
    )  # fmt: skip
    return after


async def one_change_at_a_time(tx: Tx) -> None:
    await tx.run("SELECT FROM identity.organization WHERE id = :org FOR UPDATE", org=org_of(tx))


async def administer(tx: Tx) -> OrgRole:
    """Call first in every change by an administrator. Their role was checked before this
    transaction began, and someone may have taken it away since."""
    await one_change_at_a_time(tx)
    role: OrgRole | None = await tx.value(
        "SELECT role FROM identity.membership WHERE org_id = :org AND user_id = :user"
        " AND ended_at IS NULL AND locked_at IS NULL",
        org=org_of(tx), user=tx.user_id,
    )  # fmt: skip
    if role not in ADMINS:
        raise Problem(403, "not_allowed", "Your role does not allow this")
    return role


# --- members ----------------------------------------------------------------


async def members(tx: Tx) -> list[Member]:
    rows = await tx.all(
        "SELECT m.user_id, u.name, m.role FROM identity.membership m"
        " JOIN identity.user_account u ON u.id = m.user_id"
        " WHERE m.org_id = :org AND m.ended_at IS NULL ORDER BY u.name, u.id LIMIT 500",
        org=org_of(tx),
    )
    return [Member.model_validate(r, from_attributes=True) for r in rows]


_DETAIL = (
    "SELECT m.user_id, u.name, u.email, m.role, m.extras, m.version, m.created_at AS joined_at,"
    " m.locked_at IS NOT NULL AS locked,"
    " EXISTS (SELECT FROM identity.credential c WHERE c.user_id = u.id"
    "         AND c.kind IN ('totp', 'passkey')) AS strong"
    " FROM identity.membership m JOIN identity.user_account u ON u.id = m.user_id"
    " WHERE m.org_id = :org AND m.ended_at IS NULL"
)


async def people(tx: Tx, after: tuple[str, UUID] | None, limit: int) -> list[MemberDetail]:
    """With emails and security details, for administrators."""
    rows = await tx.all(
        _DETAIL + " AND (u.name, u.id) > (:name, CAST(:id AS uuid)) ORDER BY u.name, u.id LIMIT :n",
        org=org_of(tx), name=after[0] if after else "", id=after[1] if after else UUID(int=0),
        n=limit,
    )  # fmt: skip
    return [MemberDetail.model_validate(r, from_attributes=True) for r in rows]


async def person(tx: Tx, user_id: UUID) -> MemberDetail:
    row = await tx.one(_DETAIL + " AND m.user_id = :user", org=org_of(tx), user=user_id)
    if row is None:
        raise not_found()
    return MemberDetail.model_validate(row, from_attributes=True)


async def add_member(
    tx: Tx, authz: Authz, user_id: UUID, role: OrgRole, extras: list[Extra], how: str = "created"
) -> None:
    org_id = org_of(tx)
    if how != "created":
        # Two at once must not both take the last place
        await one_change_at_a_time(tx)
        if (await standing.of(tx)).over:
            raise Problem(402, "plan_ended", "This organization can take nobody in for now")
    version = await tx.value(
        "INSERT INTO identity.membership (org_id, user_id, role, extras)"
        " VALUES (:org, :user, :role, :extras) ON CONFLICT (org_id, user_id) DO UPDATE"
        " SET role = excluded.role, extras = excluded.extras, ended_at = NULL, locked_at = NULL,"
        "     created_at = now(), version = membership.version + 1"
        " WHERE membership.ended_at IS NOT NULL RETURNING version",
        org=org_id, user=user_id, role=role, extras=extras,
    )  # fmt: skip
    if version is None:
        return  # Already a member: joining again must not change their role
    await events.emit(
        tx, MEMBER_ADDED, subject=user_id, key=org_id, data=EventData(version=version)
    )
    await audit.record(tx, "member.added", target=user_id, role=role, how=how)
    if how != "created":
        await standing.fits(tx, guest=role == "guest")
    _write_after_commit(tx, authz, user_id)


async def change_member(
    tx: Tx, authz: Authz, user_id: UUID, version: int,
    role: OrgRole | None, extras: list[Extra] | None,
) -> MemberDetail | None:  # fmt: skip
    """None when someone else changed it first."""
    by = await administer(tx)
    now = await person(tx, user_id)
    if now.version != version:
        return None
    role = role or now.role
    extras = sorted(set(now.extras if extras is None else extras))
    if role == now.role and extras == sorted(now.extras):
        return now
    if ("owner" in (role, now.role) and role != now.role) or extras != sorted(now.extras):
        # Finance, billing and the audit log are more than an administrator has
        only_owners(by)
    if role == "owner" and now.locked:
        raise Problem(409, "locked", "Unlock this person first")
    if now.role == "owner" and role != "owner":
        await _not_the_last_owner(tx, user_id)
    if "guest" in (role, now.role) and role != now.role:
        raise Problem(422, "guest_role", "Guests are invited to a project, not given a role here")
    await tx.run(
        "UPDATE identity.membership SET role = :role, extras = :extras, version = version + 1"
        " WHERE org_id = :org AND user_id = :user",
        role=role, extras=extras, org=org_of(tx), user=user_id,
    )  # fmt: skip
    await events.emit(
        tx, MEMBER_CHANGED, subject=user_id, key=org_of(tx),
        data=EventData(version=version + 1, changed=["role", "extras"]),
    )  # fmt: skip
    await audit.record(
        tx, "member.changed", target=user_id, role_before=now.role, role=role,
        extras_before=",".join(sorted(now.extras)), extras=",".join(extras),
    )  # fmt: skip
    await _withdraw_from(tx, user_id, role)
    _write_after_commit(tx, authz, user_id)
    return await person(tx, user_id)


def only_owners(by: OrgRole) -> None:
    if by != "owner":
        raise Problem(403, "owners_only", "Only an owner can do that")


async def count_other_owners(tx: Tx, user_id: UUID) -> int:
    return int(
        await tx.value(
            "SELECT count(*) FROM identity.membership WHERE org_id = :org AND role = 'owner'"
            " AND ended_at IS NULL AND locked_at IS NULL AND user_id <> :user",
            org=org_of(tx), user=user_id,
        )
    )  # fmt: skip


async def _not_the_last_owner(tx: Tx, user_id: UUID) -> None:
    """Call with the organization locked, so two owners cannot leave at the same moment. One that
    is closed needs nobody any more."""
    open_ = await tx.value(
        "SELECT status NOT IN ('closing', 'closed') FROM identity.organization WHERE id = :org",
        org=org_of(tx),
    )
    if open_ and not await count_other_owners(tx, user_id):
        raise Problem(409, "last_owner", "An organization needs an owner. Make someone else one"
                      " first")  # fmt: skip


async def _withdraw_from(tx: Tx, user_id: UUID, role: OrgRole | None) -> None:
    """Open invitations end with the right to send them. Otherwise someone about to lose their
    role could invite another address of theirs first. `role` is None when they have left; then
    invitations to them end too. Those to guests come from leads of a project: see `guests`."""
    may = {"owner": ["owner", "administrator", "member"],
           "administrator": ["administrator", "member"]}.get(role or "", [])  # fmt: skip
    for row in await tx.all(
        "UPDATE identity.invitation SET withdrawn_at = now()"
        " WHERE org_id = :org AND accepted_at IS NULL AND withdrawn_at IS NULL"
        " AND ((invited_by = :user AND role <> 'guest' AND role <> ALL(CAST(:may AS text[])))"
        "   OR (:gone AND email = (SELECT email FROM identity.user_account WHERE id = :user)))"
        " RETURNING id",
        org=org_of(tx), user=user_id, may=may, gone=role is None,
    ):  # fmt: skip
        await audit.record(tx, "invitation.withdrawn", target=row.id, kind="invitation")


async def remove_member(
    tx: Tx, authz: Authz, user_id: UUID, successor_id: UUID | None = None, *, how: str | None = None
) -> None:
    await one_change_at_a_time(tx)
    by = await administer(tx) if user_id != tx.user_id else None
    now = await person(tx, user_id)
    if now.role == "owner":
        if by:
            only_owners(by)
        await _not_the_last_owner(tx, user_id)
    if successor_id is not None and not await tx.value(
        "SELECT true FROM identity.membership WHERE org_id = :org AND user_id = :heir"
        " AND user_id <> :user AND role <> 'guest' AND ended_at IS NULL",
        org=org_of(tx), heir=successor_id, user=user_id,
    ):  # fmt: skip
        raise Problem(422, "cannot_take_over", "Choose another member of the organization")
    version = await tx.value(
        "UPDATE identity.membership SET ended_at = now(), version = version + 1"
        " WHERE org_id = :org AND user_id = :user RETURNING version",
        org=org_of(tx), user=user_id,
    )  # fmt: skip
    await events.emit(
        tx, MEMBER_ENDED, subject=user_id, key=org_of(tx),
        data=MemberEnded(version=version, successor_id=successor_id),
    )  # fmt: skip
    await audit.record(
        tx, "member.removed", target=user_id, role=now.role,
        how=how or ("left" if user_id == tx.user_id else "removed"),
        handed_to=str(successor_id) if successor_id else None,
    )  # fmt: skip
    await _withdraw_from(tx, user_id, None)
    await end_keys(tx, user_id)
    _write_after_commit(tx, authz, user_id)


async def transfer(tx: Tx, authz: Authz, to: UUID) -> None:
    """The caller is an owner. They become an administrator, and `to` becomes an owner."""
    assert tx.user_id is not None  # noqa: S101
    await one_change_at_a_time(tx)
    me, them = await person(tx, tx.user_id), await person(tx, to)
    if me.role != "owner":
        raise Problem(403, "owners_only", "Only an owner can do that")
    if to == tx.user_id or them.role == "guest" or them.locked:
        raise Problem(422, "cannot_own", "Choose another member of the organization")
    for who, role in ((them, "owner"), (me, "administrator")):
        await tx.run(
            "UPDATE identity.membership SET role = :role, version = version + 1"
            " WHERE org_id = :org AND user_id = :user",
            role=role, org=org_of(tx), user=who.user_id,
        )  # fmt: skip
        await events.emit(
            tx, MEMBER_CHANGED, subject=who.user_id, key=org_of(tx),
            data=EventData(version=who.version + 1, changed=["role"]),
        )  # fmt: skip
        _write_after_commit(tx, authz, who.user_id)
    await _withdraw_from(tx, tx.user_id, "administrator")
    await audit.record(tx, "ownership.transferred", target=to)


# --- lost access ------------------------------------------------------------


async def start_reset(tx: Tx, user_id: UUID, *, operator: bool = False) -> MemberDetail:
    """The person must still confirm by email."""
    by = None if operator else await administer(tx)
    them = await person(tx, user_id)
    if by:
        if user_id == tx.user_id:
            raise Problem(422, "own_reset", "Someone else has to start a reset for you")
        if them.role == "owner":
            only_owners(by)
    if them.locked:
        raise Problem(409, "locked", "Unlock this person first")
    # Only our own earlier link. Another organization's, or their own recovery, is not ours to end
    await flows.cancel(tx, "enrol", user_id, org=org_of(tx))
    flow = await flows.begin(
        tx, "enrol", user_id=user_id, lasts=flows.LONG,
        purpose="reset", email=them.email, org=str(org_of(tx)),
    )  # fmt: skip
    name = (await detail(tx)).name
    await mails.queue(tx, "account_reset", them.email, flow=str(flow.id), org=name)
    await audit.record(tx, "account.reset_started", target=user_id)
    return them


async def finish_reset(tx: Tx, user_id: UUID, approved_by: UUID) -> None:
    """Every old way in is gone. Other organizations did not approve this, so they stay closed
    until one of their own administrators does."""
    rows = await tx.all(
        "SELECT org_id FROM identity.membership WHERE user_id = :user AND ended_at IS NULL",
        user=user_id,
    )
    if approved_by not in {r.org_id for r in rows}:
        raise flows.expired()  # They were removed after the reset was started
    for row in rows:
        async with tx.within(row.org_id):
            lock = row.org_id != approved_by
            await tx.run(
                "UPDATE identity.membership SET version = version + 1,"
                " locked_at = CASE WHEN :lock THEN now() END WHERE org_id = :org AND user_id = :u",
                lock=lock, org=row.org_id, u=user_id,
            )  # fmt: skip
            await audit.record(tx, "account.reset", target=user_id, locked="yes" if lock else "no")


async def unlock(tx: Tx, user_id: UUID, *, operator: bool = False) -> MemberDetail:
    by = None if operator else await administer(tx)
    them = await person(tx, user_id)
    if by and them.role == "owner":
        only_owners(by)
    if user_id == tx.user_id or not them.locked:
        raise Problem(409, "not_locked", "This person is not locked")
    if not await tx.run(
        "UPDATE identity.membership SET locked_at = NULL, version = version + 1"
        " WHERE org_id = :org AND user_id = :user AND version = :version",
        org=org_of(tx), user=user_id, version=them.version,
    ):  # fmt: skip
        # Perhaps locked again by a second reset, which nobody here has looked at
        raise Problem(409, "changed", "This person changed just now. Look again, then retry")
    await audit.record(tx, "member.unlocked", target=user_id)
    return await person(tx, user_id)


# --- grants in the permission engine ----------------------------------------


def _grants(org_id: UUID, user_id: UUID, role: str, extras: list[Extra]) -> list[Grant]:
    return [Grant(f"user:{user_id}", r, f"organization:{org_id}") for r in (role, *extras)]


def _write_after_commit(tx: Tx, authz: Authz, user_id: UUID) -> None:
    db, org_id = tx.db, org_of(tx)

    async def write() -> None:
        async with db.transaction(Module.IDENTITY, org_id=org_id) as after:
            await _write_grants(after, authz, user_id)

    tx.after_commit(write)


async def _write_grants(tx: Tx, authz: Authz, user_id: UUID) -> None:
    """The row stays locked while the engine is told, so an older state never arrives last."""
    org_id = org_of(tx)
    row = await tx.one(
        "SELECT role, extras, ended_at FROM identity.membership"
        " WHERE org_id = :org AND user_id = :user FOR UPDATE",
        org=org_id, user=user_id,
    )  # fmt: skip
    wanted = _grants(org_id, user_id, row.role, row.extras) if row and not row.ended_at else []
    await authz.replace_grants(f"organization:{org_id}", wanted, user=f"user:{user_id}")


class MembershipGrants(Reader):
    """Keeps the permission engine equal to the membership table, whatever happened before."""

    name = "identity.membership_grants"
    topics = ("identity.events",)
    module = Module.IDENTITY
    authz: Authz

    async def handle(self, tx: Tx, event: Envelope) -> None:
        if event.type in (MEMBER_ADDED.name, MEMBER_CHANGED.name, MEMBER_ENDED.name):
            await _write_grants(tx, self.authz, UUID(event.subject))
