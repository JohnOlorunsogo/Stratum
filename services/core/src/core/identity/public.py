"""What other modules may use: who is asking, and whether they belong to the organization."""

import asyncio
from collections.abc import Collection
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import Depends, Request, Response
from fastapi.dependencies.models import Dependant
from fastapi.routing import APIRoute
from pydantic import Field, model_validator
from sqlalchemy.ext.asyncio import AsyncEngine

from core.identity import (
    accounts,
    acting,
    api_keys,
    buying,
    closing,
    exporting,
    firm,
    guests,
    mails,
    pictures,
    sessions,
    sso,
    standing,
    teams,
)
from core.identity.addresses import Email, count_invitation, slow_mail_to
from core.identity.firm import FirmPeople, ToDo, WaysIn
from core.identity.former import ACCOUNT_DELETED
from core.identity.guests import GUEST_JOINED, GuestInvitation
from core.identity.mails import MAIL_REQUESTED, Mail, letter
from core.identity.organizations import (
    MEMBER_ADDED,
    MEMBER_CHANGED,
    MEMBER_ENDED,
    ORG_CHANGED,
    Organization,
    of_person,
)
from core.identity.pictures import PersonPicture
from core.identity.sessions import SESSION_ENDED, Need, OrgRole, SignedIn, User
from core.identity.taking import TAKING
from core.identity.teams import TEAM_CHANGED, TEAM_ENDED
from core.kit.api import Body
from core.kit.caller import current_caller
from core.kit.config import settings
from core.kit.db import Module
from core.kit.errors import Problem, not_found
from core.kit.events import Envelope
from core.kit.keys import keys
from core.kit.limits import ORGANIZATION, PERSON
from core.kit.logs import current_org
from core.kit.plans import Plan, Standing
from core.kit.runtime import Run, Runtime

__all__ = [
    "ACCOUNT_DELETED",
    "GUEST_JOINED",
    "MAIL_REQUESTED",
    "MEMBER_ADDED",
    "MEMBER_CHANGED",
    "MEMBER_ENDED",
    "TAKING",
    "TEAM_ENDED",
    "CurrentUser",
    "Email",
    "FirmPeople",
    "GuestInvitation",
    "InOrg",
    "Mail",
    "OrgContext",
    "PersonPicture",
    "PushAddress",
    "Recently",
    "Session",
    "ToDo",
    "WaysIn",
    "account_copy",
    "acting_for",
    "begin_closing",
    "closed_organizations",
    "drop_push_address",
    "ends_access",
    "ensure_recent",
    "ensure_strong",
    "find_mail",
    "firm_people",
    "firm_sign_in",
    "firm_to_do",
    "forget_sso",
    "guest_addresses",
    "guest_invitations",
    "head_count",
    "invite_guest",
    "letter",
    "mail_address",
    "may_close",
    "members_by_email",
    "names",
    "needs_session",
    "org_for_access",
    "org_name",
    "pictures_of",
    "push_addresses",
    "remind_of_closing",
    "roles_of",
    "say_goodbye",
    "set_plan",
    "shut_for_good",
    "standing_of",
    "take_back_closing",
    "team_ids",
    "team_names",
    "team_people",
    "teams_of",
    "withdraw_guest",
]  # fmt: skip


class PushAddress(Body):
    platform: Literal["ios", "android"]
    token: str = Field(max_length=400)
    sandbox: bool = Field(default=False, description="From Apple's test service")

    @model_validator(mode="after")
    def _shape(self) -> PushAddress:
        # It becomes part of an address we call
        good = "0123456789abcdefABCDEF" if self.platform == "ios" else None
        plain = self.token.replace("-", "").replace("_", "").replace(":", "")
        if len(self.token) < 20 or not (
            all(c in good for c in self.token) if good else plain.isascii() and plain.isalnum()
        ):
            raise ValueError("not a push token")
        return self


def access_cookie() -> str:
    # Browsers accept a __Host- cookie only over https, from this exact host
    return "__Host-access" if settings().secure_cookies else "access"


def access_of(request: Request) -> str | None:
    """A browser sends it by itself, in a cookie. The app on a phone says it."""
    kind, _, token = request.headers.get("authorization", "").partition(" ")
    if kind.lower() == "bearer":
        return token or None
    return request.cookies.get(access_cookie())


def _sign_in_required() -> Problem:
    return Problem(401, "sign_in_required", "Sign in to continue")


_IN_ORG = "/v1/orgs/{org_id}"
# All that a session can do outside its organization when only the organization's own system said
# who it is. Whoever runs that must not get at the rest of the person's account, nor see it
_BY_COMPANY = frozenset({
    "signOut", "getMe", "allowPhone", "setPushAddress", "removePushAddress",
    "continueSingleSignOn",
})  # fmt: skip
# What an owner can still do while the organization is closed to everyone. By us: stop paying for
# it. By one of them: that, take everything along, and change their mind
_PAYING = frozenset({"getOurPlan", "cancelPlan", "openInvoices"})
_WHILE_CLOSED: dict[Need, frozenset[str]] = {
    "suspended": _PAYING,
    "closing": _PAYING | {
        "keepOrganization", "listWholeExports", "askForWholeExport", "openWholeExport",
        "removeWholeExport",
    },
}  # fmt: skip


def _confirm() -> Problem:
    return Problem(403, "confirm_sign_in", "Confirm it is you to continue")


async def _session(request: Request, response: Response, run: Run) -> SignedIn:
    token = access_of(request)
    if token and api_keys.is_key(token):
        raise api_keys.refuse()
    found = await sessions.who(run.db, token) if token else None
    if found is None:
        raise _sign_in_required()
    route = request.scope["route"]
    if (
        not found.own
        and route.operation_id not in _BY_COMPANY
        and not route.path.startswith(f"{_IN_ORG}/")
    ):
        raise _confirm()
    left = await run.limits.hit(PERSON, str(found.user.id))
    response.headers.update(left.headers)
    return found


Session = Annotated[SignedIn, Depends(_session)]


def needs_session(route: APIRoute) -> bool:
    """Whether an API key is refused there."""

    def asks(d: Dependant) -> bool:
        return d.call is _session or any(map(asks, d.dependencies))

    return asks(route.dependant) or route.operation_id in api_keys.NOT_WITH_A_KEY


async def _user(session: Session) -> User:
    return session.user


CurrentUser = Annotated[User, Depends(_user)]


def ensure_recent(session: SignedIn, org_id: UUID | None = None) -> None:
    """Inside an organization, coming through its own system just now is enough."""
    if not (session.recent_in(org_id) if org_id else session.recent):
        raise _confirm()


async def ensure_strong(run: Runtime, session: SignedIn) -> None:
    """To change how someone signs in, a session must be as strong as the account can be.
    Otherwise whoever holds their Google account alone could give themself a second factor."""
    if session.strong:
        return
    async with run.db.transaction(Module.IDENTITY, org_id=None, user_id=session.user.id) as tx:
        if await accounts.has_second_factor(tx, session.user.id):
            raise Problem(403, "second_factor_first", "Use your second factor to continue")


async def _recently(request: Request, session: Session) -> SignedIn:
    inside = request.scope["route"].path.startswith(_IN_ORG)
    ensure_recent(session, UUID(request.path_params["org_id"]) if inside else None)
    return session


# For sensitive changes: the person proved who they are in the last 10 minutes
Recently = Annotated[SignedIn, Depends(_recently)]


@dataclass(frozen=True)
class OrgContext:
    org_id: UUID
    user_id: UUID
    role: OrgRole
    extras: tuple[str, ...]
    members_create_projects: bool
    standing: Standing


def _context(org_id: UUID, entry: sessions.Entry) -> OrgContext:
    assert entry.role is not None and entry.standing is not None  # noqa: S101, PT018
    return OrgContext(
        org_id, entry.user_id, entry.role, entry.extras, entry.members_create_projects,
        entry.standing,
    )  # fmt: skip


_NEEDS: dict[Need, str] = {
    "suspended": "This organization is closed for now. Its owners have been told why",
    "closing": "An owner closed this organization. Everything in it will be deleted",
    "held": "We are still checking this organization",
    "locked": "An administrator must let you back in after your account was reset",
    "second_factor": "This organization asks for a second factor",
    "sign_in_again": "This organization asks you to sign in again",
    "single_sign_on": "This organization asks you to come through its own sign-in",
}


# All that guests can call in an organization, whatever role a project may have given them. What is
# added elsewhere stays closed to them until it is named here
_FOR_GUESTS = ("/portal/", "/notifications", "/notification-preferences")


def _for_guests(request: Request) -> bool:
    path = request.scope["route"].path.removeprefix(_IN_ORG)
    leaving = (request.method, path) == ("DELETE", "/members/{user_id}")
    return leaving or path.startswith(_FOR_GUESTS)


async def _by_key(org_id: UUID, token: str, request: Request, run: Runtime) -> sessions.Entry:
    found = await api_keys.enter(run.db, token, org_id)
    if found is None:
        # Not whether it ended, or is for another organization
        await run.limits.hit(PERSON, current_caller.get().network)
        raise Problem(401, "unknown_key", "This API key does not work here, or no longer")
    entry, name, may_write = found
    api_keys.allow(request.scope["route"].operation_id, request.method, may_write=may_write)
    current_caller.set(replace(current_caller.get(), key=name))
    return entry


async def _org(org_id: UUID, request: Request, response: Response, run: Run) -> OrgContext:
    token = access_of(request)
    counted: UUID | None = None
    if token and api_keys.is_key(token):
        entry: sessions.Entry | None = await _by_key(org_id, token, request, run)
        assert entry is not None  # noqa: S101
        # Counted by itself, so a busy program does not slow its person down
        counted = entry.session_id
    else:
        read = keys().read_access_token(token) if token else None
        entry = await sessions.enter(run.db, read[1], org_id) if read else None
    if entry is None:
        raise _sign_in_required()
    if entry.role is None:
        # Counted too, so guessing organizations is as limited as anything else
        await run.limits.hit(PERSON, str(entry.user_id))
        raise not_found()
    left, _ = await asyncio.gather(
        run.limits.hit(PERSON, str(counted or entry.user_id)),
        run.limits.hit(ORGANIZATION, str(org_id)),
    )
    response.headers.update(left.headers)
    need = entry.need
    if (
        need and entry.role == "owner"
        and request.scope["route"].operation_id in _WHILE_CLOSED.get(need, ())
    ):  # fmt: skip
        need = entry.beside
    if need:
        raise Problem(403, need, _NEEDS[need])
    if entry.role == "guest" and not _for_guests(request):
        raise not_found()
    current_org.set(org_id)
    found = _context(org_id, entry)
    if request.method not in ("GET", "HEAD"):
        found.standing.allow(request.scope["route"].operation_id, guest=entry.role == "guest")
    return found


InOrg = Annotated[OrgContext, Depends(_org)]


async def acting_for(run: Runtime, org_id: UUID, user_id: UUID) -> OrgContext | None:
    """For what someone asked for and that goes on without them. Ask again and again: None as
    soon as they could not come in themself. Guests cannot ask for such things."""
    entry = await acting.enter(run.db, user_id, org_id)
    return _context(org_id, entry) if entry else None


async def org_for_access(
    run: Runtime, org_id: UUID, *, access: str | None, session_id: UUID | None
) -> tuple[UUID, OrgContext | None] | None:
    """For Realtime: the session, and the organization if it may be entered now.

    An access token opens the first time. After that the session's id is enough, because only
    Realtime can ask, and the token runs out while a screen stays open.
    """

    if session_id is None:
        read = keys().read_access_token(access or "")
        if read is None:
            return None
        session_id = read[1]
    entry = await sessions.enter(run.db, session_id, org_id)
    if entry is None:
        return None
    if entry.role is None or entry.need:
        return session_id, None
    return session_id, _context(org_id, entry)


def ends_access(event: Envelope) -> str | None:
    """The session, person or organization that may have lost access to a screen that is open."""
    if event.type in (TEAM_CHANGED.name, TEAM_ENDED.name):
        return str(event.orgid)
    if event.type in (
        SESSION_ENDED.name, MEMBER_CHANGED.name, MEMBER_ENDED.name, ORG_CHANGED.name,
    ):  # fmt: skip
        return event.subject
    return None


async def is_running(run: Runtime, org_id: UUID) -> bool:
    """Not held, suspended, closing or closed. People see that at the door. This is for what goes
    on without them."""
    async with run.db.transaction(Module.IDENTITY, org_id=org_id) as tx:
        return bool(
            await tx.value(
                "SELECT status = 'active' FROM identity.organization WHERE id = :org", org=org_id
            )
        )


async def standing_of(run: Runtime, org_id: UUID) -> Standing:
    async with run.db.transaction(Module.IDENTITY, org_id=org_id) as tx:
        return await standing.of(tx)


async def head_count(run: Runtime, org_id: UUID) -> tuple[int, int]:
    """Those who work here, and guests."""
    async with run.db.transaction(Module.IDENTITY, org_id=org_id) as tx:
        return await standing.count(tx)


async def firm_people(run: Runtime, org_id: UUID) -> FirmPeople:
    async with run.db.transaction(Module.IDENTITY, org_id=org_id) as tx:
        return await firm.people(tx)


async def firm_sign_in(run: Runtime, org_id: UUID) -> WaysIn:
    """Show it only to who administers the organization. The same goes for the next one."""
    async with run.db.transaction(Module.IDENTITY, org_id=org_id) as tx:
        return await firm.sign_in(tx)


async def firm_to_do(run: Runtime, org_id: UUID) -> list[ToDo]:
    async with run.db.transaction(Module.IDENTITY, org_id=org_id) as tx:
        return await firm.to_do(tx)


async def set_plan(
    run: Runtime, org_id: UUID, plan: Plan, ends_at: datetime | None, *, answer: int,
    failing: bool = False,
) -> None:  # fmt: skip
    """`answer` counts up, so an older one that arrives last changes nothing."""
    async with run.db.transaction(Module.IDENTITY, org_id=org_id) as tx:
        await buying.put(tx, plan, ends_at, answer=answer, failing=failing)


async def export_asked(run: Runtime, org_id: UUID, by: UUID) -> None:
    async with run.db.transaction(Module.IDENTITY, org_id=org_id) as tx:
        await exporting.asked(tx, by)


async def support_allowed(run: Runtime, org_id: UUID, by: UUID, hours: int) -> None:
    """All owners hear of it, and how to end it."""
    async with run.db.transaction(Module.IDENTITY, org_id=org_id) as tx:
        who = await tx.value("SELECT name FROM identity.user_account WHERE id = :id", id=by)
        await mails.to_owners(tx, "support_allowed", by=who, hours=str(hours))


async def export_finished(run: Runtime, org_id: UUID, to: UUID, *, good: bool) -> None:
    async with run.db.transaction(Module.IDENTITY, org_id=org_id) as tx:
        await exporting.finished(tx, to, good=good)


async def may_close(run: Runtime, org_id: UUID, name: str) -> None:
    async with run.db.transaction(Module.IDENTITY, org_id=org_id) as tx:
        await closing.check(tx, org_id, name)


async def begin_closing(run: Runtime, org_id: UUID, by: UUID, name: str) -> datetime:
    async with run.db.transaction(Module.IDENTITY, org_id=org_id, user_id=by) as tx:
        return await closing.begin(tx, org_id, name)


async def take_back_closing(run: Runtime, org_id: UUID, by: UUID) -> None:
    async with run.db.transaction(Module.IDENTITY, org_id=org_id, user_id=by) as tx:
        await closing.take_back(tx, org_id)


async def remind_of_closing(engine: AsyncEngine, run: Runtime) -> int:
    return await closing.remind(engine, run.db)


async def closed_organizations(engine: AsyncEngine) -> list[UUID]:
    """Whose time has run out."""
    return await closing.due(engine)


async def shut_for_good(run: Runtime, org_id: UUID) -> str | None:
    """Returns the plan it had. None: it is open again."""
    async with run.db.transaction(Module.IDENTITY, org_id=org_id) as tx:
        return await closing.shut(tx, org_id)


async def forget_sso(run: Runtime, org_id: UUID) -> None:
    async with run.db.transaction(Module.IDENTITY, org_id=org_id) as tx:
        await sso.forget_system(tx)


async def say_goodbye(run: Runtime, org_id: UUID) -> None:
    async with run.db.transaction(Module.IDENTITY, org_id=org_id) as tx:
        await closing.say_goodbye(tx, org_id)


async def team_ids(run: Runtime, org_id: UUID) -> list[UUID]:
    async with run.db.transaction(Module.IDENTITY, org_id=org_id) as tx:
        rows = await tx.all("SELECT id FROM identity.team WHERE org_id = :org", org=org_id)
    return [r.id for r in rows]


async def find_mail(run: Runtime, mail_id: UUID) -> Mail | None:
    return await mails.find(run.db, mail_id)


async def mail_address(run: Runtime, org_id: UUID, user_id: UUID) -> str | None:
    """Where to write to someone about their work here. None once they left, or while the
    organization is closed."""
    async with run.db.transaction(Module.IDENTITY, org_id=org_id) as tx:
        found: str | None = await tx.value(
            "SELECT u.email FROM identity.membership m"
            " JOIN identity.user_account u ON u.id = m.user_id"
            " JOIN identity.organization o ON o.id = m.org_id AND o.status = 'active'"
            " WHERE m.org_id = :org AND m.user_id = :who AND m.ended_at IS NULL",
            org=org_id, who=user_id,
        )  # fmt: skip
    return found


async def guest_addresses(run: Runtime, org_id: UUID, ids: Collection[UUID]) -> dict[UUID, str]:
    """Of those who are guests here. The team knows them, because it invited them by it."""
    if not ids:
        return {}
    async with run.db.transaction(Module.IDENTITY, org_id=org_id) as tx:
        rows = await tx.all(
            "SELECT m.user_id, u.email FROM identity.membership m"
            " JOIN identity.user_account u ON u.id = m.user_id"
            " WHERE m.org_id = :org AND m.user_id = ANY(:ids) AND m.role = 'guest'"
            " AND m.ended_at IS NULL",
            org=org_id, ids=list(ids),
        )  # fmt: skip
    return {r.user_id: r.email for r in rows}


async def push_addresses(run: Runtime, org_id: UUID, user_id: UUID) -> list[PushAddress]:
    from core.identity import phones

    async with run.db.transaction(Module.IDENTITY, org_id=org_id) as tx:
        return await phones.addresses(tx, user_id)


async def drop_push_address(run: Runtime, address: PushAddress) -> None:
    """The app is no longer on that phone."""
    async with run.db.transaction(Module.IDENTITY, org_id=None) as tx:
        await tx.run(
            "DELETE FROM identity.push_address WHERE platform = :platform AND token = :token",
            platform=address.platform, token=address.token,
        )  # fmt: skip


async def org_name(run: Runtime, org_id: UUID) -> str:
    async with run.db.transaction(Module.IDENTITY, org_id=org_id) as tx:
        name: str = await tx.value(
            "SELECT name FROM identity.organization WHERE id = :org", org=org_id
        )
    return name


async def names(run: Runtime, org_id: UUID, ids: Collection[UUID]) -> dict[UUID, str]:
    """Names of people who are or were in the organization."""
    async with run.db.transaction(Module.IDENTITY, org_id=org_id) as tx:
        rows = await tx.all(
            "SELECT u.id, u.name FROM identity.membership m"
            " JOIN identity.user_account u ON u.id = m.user_id"
            " WHERE m.org_id = :org AND u.id = ANY(:ids)",
            org=org_id, ids=list(ids),
        )  # fmt: skip
    return {r.id: r.name for r in rows}


async def pictures_of(run: Runtime, org_id: UUID, ids: Collection[UUID]) -> list[PersonPicture]:
    """Ask first whether the reader may see these people."""
    if not ids:
        return []
    async with run.db.transaction(Module.IDENTITY, org_id=org_id) as tx:
        return await pictures.of(tx, ids)


async def members_by_email(run: Runtime, org_id: UUID, emails: Collection[str]) -> dict[str, UUID]:
    """Those of these addresses that belong to a member now, in small letters. Show nobody who
    could not see the people anyway which addresses are missing."""
    if not emails:
        return {}
    async with run.db.transaction(Module.IDENTITY, org_id=org_id) as tx:
        rows = await tx.all(
            "SELECT u.id, lower(u.email) AS email FROM identity.membership m"
            " JOIN identity.user_account u ON u.id = m.user_id"
            " WHERE m.org_id = :org AND m.ended_at IS NULL AND lower(u.email) = ANY(:emails)",
            org=org_id, emails=[e.lower() for e in emails],
        )  # fmt: skip
    return {r.email: r.id for r in rows}


async def roles_of(run: Runtime, org_id: UUID, ids: Collection[UUID]) -> dict[UUID, OrgRole]:
    """Those of these people who belong to the organization now."""
    async with run.db.transaction(Module.IDENTITY, org_id=org_id) as tx:
        rows = await tx.all(
            "SELECT user_id, role FROM identity.membership"
            " WHERE org_id = :org AND user_id = ANY(:ids) AND ended_at IS NULL",
            org=org_id, ids=list(ids),
        )  # fmt: skip
    return {r.user_id: r.role for r in rows}


async def teams_of(run: Runtime, org_id: UUID, user_id: UUID) -> list[UUID]:
    async with run.db.transaction(Module.IDENTITY, org_id=org_id) as tx:
        return await teams.of_person(tx, user_id)


async def team_people(
    run: Runtime, org_id: UUID, team_ids: Collection[UUID]
) -> dict[UUID, set[UUID]]:
    if not team_ids:
        return {}
    async with run.db.transaction(Module.IDENTITY, org_id=org_id) as tx:
        return await teams.people_of(tx, team_ids)


async def team_names(run: Runtime, org_id: UUID, ids: Collection[UUID]) -> dict[UUID, str]:
    """Those of these teams that exist."""
    if not ids:
        return {}
    async with run.db.transaction(Module.IDENTITY, org_id=org_id) as tx:
        rows = await tx.all(
            "SELECT id, name FROM identity.team WHERE org_id = :org AND id = ANY(:ids)",
            org=org_id, ids=list(ids),
        )  # fmt: skip
    return {r.id: r.name for r in rows}


# --- guests. Ask whether the person may do this before calling ---------------


async def invite_guest(run: Runtime, org: OrgContext, project_id: UUID, email: str) -> UUID | None:
    """Writes to them either way. Returns the person when they are a guest here already, who then
    needs no invitation."""
    await count_invitation(run, org.org_id, org.user_id)
    async with run.db.transaction(Module.IDENTITY, org_id=org.org_id, user_id=org.user_id) as tx:
        found = await guests.invite(tx, project_id, email)
        await slow_mail_to(run, email, "invite")
        return found


async def guest_invitations(run: Runtime, org_id: UUID, project_id: UUID) -> list[GuestInvitation]:
    async with run.db.transaction(Module.IDENTITY, org_id=org_id) as tx:
        return await guests.invited_to(tx, project_id)


async def withdraw_guest(
    run: Runtime, org: OrgContext, project_id: UUID, invitation_id: UUID
) -> None:
    async with run.db.transaction(Module.IDENTITY, org_id=org.org_id, user_id=org.user_id) as tx:
        await guests.withdraw(tx, project_id, invitation_id)


async def account_copy(run: Runtime, me: SignedIn) -> tuple[dict[str, Any], list[Organization]]:
    """What the account holds, without secrets, and the organizations they are in."""
    async with run.db.transaction(Module.IDENTITY, org_id=None, user_id=me.user.id) as tx:
        account = {
            name: [dict(r._mapping) for r in await tx.all(sql, who=me.user.id)]
            for name, sql in _ACCOUNT.items()
        }
    return account, await of_person(run.db, me)


_ACCOUNT = {
    "account": (
        "SELECT id, email, name, locale, time_zone, created_at FROM identity.user_account"
        " WHERE id = :who"
    ),
    "picture": (
        "SELECT 'image/webp' AS kind, translate(encode(image, 'base64'), E'\\n', '') AS base64,"
        " changed_at"
        " FROM identity.picture WHERE user_id = :who"
    ),
    "ways_to_sign_in": (
        "SELECT kind, name, created_at, last_used_at FROM identity.credential"
        " WHERE user_id = :who ORDER BY created_at"
    ),
    "sign_ins": (
        "SELECT device, ip, methods, phone, started_at, ended_at FROM identity.session"
        " WHERE user_id = :who ORDER BY started_at"
    ),
    "memberships": (
        "SELECT org_id, role, created_at AS joined_at, ended_at FROM identity.membership"
        " WHERE user_id = :who ORDER BY created_at"
    ),
    "requests_to_join": (
        "SELECT org_id, created_at, decided_at, approved FROM identity.join_request"
        " WHERE user_id = :who ORDER BY created_at"
    ),
}
