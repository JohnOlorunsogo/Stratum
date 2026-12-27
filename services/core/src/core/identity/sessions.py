"""Sessions: a 10-minute access token, and a refresh token that works once.

A session is a family of refresh tokens. Each token holds the session and a number, signed. The
session row knows the latest number, so an older one shows that a token was used twice.
"""

import hashlib
import json
import secrets
import struct
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Literal
from uuid import UUID, uuid7

from pydantic import BaseModel

from core.identity import mails
from core.kit import audit, events
from core.kit.caller import current_caller, device_name
from core.kit.db import Database, Module, Tx
from core.kit.events import EventData
from core.kit.keys import keys
from core.kit.plans import Standing

SESSION_ENDED = events.define("identity.session.ended", "identity.events", EventData)

LONGEST = timedelta(days=30)
# Two tabs may refresh at the same moment. Within this time the old token gives the same new one.
SAME_MOMENT = timedelta(seconds=10)
# Sensitive changes need a sign-in this recent
RECENT = timedelta(minutes=10)
# How long coming through an organization's own system lasts, unless it says otherwise. Whoever
# was shut out over there is shut out here by then
PASS_LASTS = timedelta(days=7)

OrgRole = Literal["owner", "administrator", "member", "guest"]
Method = Literal["password", "totp", "recovery_code", "passkey", "google", "microsoft", "sso"]
EndReason = Literal["sign_out", "ended_by_user", "reused", "reset", "changed"]
# What stands between a member and their organization. None: nothing
Need = Literal[
    "suspended", "closing", "held", "locked", "second_factor", "sign_in_again", "single_sign_on",
]  # fmt: skip


class User(BaseModel):
    id: UUID
    email: str
    name: str
    locale: str
    time_zone: str


@dataclass(frozen=True)
class SignedIn:
    user: User
    session_id: UUID
    confirmed_at: datetime
    strong: bool
    # False: only an organization's system said who this is. Its word counts there and nowhere else
    own: bool
    through: Mapping[str, str]

    @property
    def recent(self) -> bool:
        return datetime.now(UTC) - self.confirmed_at < RECENT

    def recent_in(self, org_id: UUID) -> bool:
        at = self.through.get(str(org_id))
        passed = at is not None and datetime.now(UTC) - datetime.fromisoformat(at) < RECENT
        return passed or (self.own and self.recent)


@dataclass(frozen=True)
class Entry:
    """A session at the door of an organization."""

    user_id: UUID
    session_id: UUID
    role: OrgRole | None
    need: Need | None
    extras: tuple[str, ...]
    members_create_projects: bool
    standing: Standing | None
    # What would stand between them if the organization were not suspended
    beside: Need | None = None


@dataclass(frozen=True)
class Tokens:
    access: str
    refresh: str
    device: str | None = None


class SessionInfo(BaseModel):
    id: UUID
    device: str
    ip: str | None
    started_at: datetime
    last_used_at: datetime
    current: bool


# --- refresh tokens ---------------------------------------------------------


def _refresh_token(session_id: UUID, number: int) -> str:
    return keys().token("refresh", session_id.bytes + struct.pack(">I", number))


def _read_refresh_token(token: str) -> tuple[UUID, int] | None:
    data = keys().read_token("refresh", token, 20)
    return (UUID(bytes=data[:16]), struct.unpack(">I", data[16:])[0]) if data else None


# --- starting ---------------------------------------------------------------


async def audit_everywhere(
    tx: Tx, user_id: UUID, action: audit.Action, *, target: UUID | None = None,
    kind: audit.Target = "user", **detail: str | None,
) -> None:  # fmt: skip
    """Something a person did to their own account concerns every organization they are in."""
    actor = tx.user_id
    if action == "session.failed":
        tx.user_id = None  # Whoever failed to sign in is the one thing we do not know
    for row in await tx.all(
        "SELECT org_id FROM identity.membership WHERE user_id = :user AND ended_at IS NULL",
        user=user_id,
    ):
        async with tx.within(row.org_id):
            await audit.record(tx, action, target=target or user_id, kind=kind, **detail)
    tx.user_id = actor


async def start(
    tx: Tx, user_id: UUID, methods: list[Method], *, strong: bool, device: str | None,
    phone: bool = False, confirmed_at: datetime | None = None, own: bool = True,
    through: Mapping[str, str] | None = None,
) -> Tokens:  # fmt: skip
    """`tx` acts as this user. `device` is the browser's lasting cookie, if it has one."""
    assert tx.user_id == user_id  # noqa: S101
    caller = current_caller.get()
    session_id = uuid7()
    name = device_name(caller.agent)
    await tx.run(
        "INSERT INTO identity.session"
        " (id, user_id, methods, strong, device, ip, expires_at, phone, confirmed_at,"
        "  own, through)"
        " VALUES (:id, :user, :methods, :strong, :device, :ip, now() + :longest, :phone,"
        "   coalesce(CAST(:confirmed AS timestamptz), now()), :own, CAST(:through AS jsonb))",
        id=session_id, user=user_id, methods=methods, strong=strong, device=name,
        ip=caller.ip, longest=LONGEST, phone=phone, confirmed=confirmed_at,
        own=own, through=json.dumps(dict(through or {})),
    )  # fmt: skip
    new_device = await _remember_device(tx, user_id, device, name)
    if own:
        await audit_everywhere(
            tx, user_id, "session.started", target=session_id, kind="session",
            method="+".join(methods),
        )  # fmt: skip
    else:
        for org in through or {}:
            async with tx.within(UUID(org)):
                await audit.record(
                    tx, "session.started", target=session_id, kind="session",
                    method="+".join(methods),
                )  # fmt: skip
    return Tokens(
        keys().access_token(user_id, session_id), _refresh_token(session_id, 0), new_device
    )


def device_hash(token: str | None) -> bytes:
    return hashlib.sha256((token or "").encode()).digest()


async def _remember_device(tx: Tx, user_id: UUID, token: str | None, name: str) -> str | None:
    """Returns a new cookie when this browser has not signed this person in before."""
    digest = device_hash(token)
    known = await tx.run(
        "UPDATE identity.device SET seen_at = now() WHERE user_id = :user AND token_hash = :hash",
        user=user_id, hash=digest,
    )  # fmt: skip
    if token and known:
        return None
    others = await tx.value(
        "SELECT EXISTS (SELECT FROM identity.device WHERE user_id = :user)", user=user_id
    )
    if others:
        email = await tx.value(
            "SELECT email FROM identity.user_account WHERE id = :user", user=user_id
        )
        await mails.queue(tx, "new_device", email, device=name, at=clock())
    # One cookie serves everyone who uses this browser
    token = token or secrets.token_urlsafe(32)
    await tx.run(
        "INSERT INTO identity.device (user_id, token_hash) VALUES (:user, :hash)",
        user=user_id, hash=device_hash(token),
    )  # fmt: skip
    return token


def clock() -> str:
    return datetime.now(UTC).strftime("%H:%M on %-d %B %Y")


async def confirm(tx: Tx, session_id: UUID, methods: list[Method], *, strong: bool) -> None:
    """The person proved again who they are, without starting a new session. The session is then
    as strong as this proof: an earlier second factor does not make up for a weaker one now."""
    await tx.run(
        "UPDATE identity.session SET confirmed_at = now(), strong = :strong, own = true,"
        " methods = ARRAY(SELECT DISTINCT unnest(methods || CAST(:methods AS text[])))"
        " WHERE id = :id AND ended_at IS NULL",
        id=session_id, strong=strong, methods=methods,
    )  # fmt: skip


def now_through(org_id: UUID) -> dict[str, str]:
    return {str(org_id): datetime.now(UTC).isoformat()}


async def come_through(tx: Tx, session_id: UUID, org_id: UUID) -> None:
    """The person of this session came through the organization's own system."""
    await tx.run(
        "UPDATE identity.session SET through = through || CAST(:new AS jsonb),"
        "   confirmed_at = CASE WHEN own THEN confirmed_at ELSE now() END"
        " WHERE id = :id AND ended_at IS NULL",
        id=session_id, new=json.dumps(now_through(org_id)),
    )  # fmt: skip


async def strengthen(tx: Tx, session_id: UUID, method: Method) -> None:
    """A second factor on top of a recent first one. Not a new sign-in, so the clock runs on."""
    await tx.run(
        "UPDATE identity.session SET strong = true,"
        " methods = ARRAY(SELECT DISTINCT unnest(methods || CAST(:method AS text)))"
        " WHERE id = :id AND ended_at IS NULL",
        id=session_id, method=method,
    )  # fmt: skip


# --- continuing -------------------------------------------------------------


async def refresh(db: Database, token: str, *, attempt: str | None = None) -> Tokens | None:
    """Tokens of a browser stay in its cookies, and those of a phone out of them. A phone names its
    `attempt`: when the reply was lost it asks again under the same name, however much later. The
    old token under any other name comes from a thief, or from the owner after a thief."""
    read = _read_refresh_token(token)
    if read is None:
        return None
    session_id, number = read
    named = hashlib.sha256(attempt.encode()).digest() if attempt else None
    async with db.transaction(Module.IDENTITY, org_id=None) as tx:
        # First the lock, then the look: a second tab waits here and then sees the new number
        await tx.run("SELECT FROM identity.session WHERE id = :id FOR UPDATE", id=session_id)
        row = await tx.one(
            "SELECT s.user_id, s.refresh_count, s.device, u.email,"
            "       CASE WHEN s.phone THEN s.refresh_attempt = CAST(:named AS bytea)"
            "         ELSE now() - s.refreshed_at < :moment END AS again"
            " FROM identity.live_session s JOIN identity.user_account u ON u.id = s.user_id"
            " WHERE s.id = :id AND s.phone = :phone",
            id=session_id, moment=SAME_MOMENT, named=named, phone=attempt is not None,
        )  # fmt: skip
        if row is None or number > row.refresh_count:
            return None
        latest = row.refresh_count
        if number == latest:
            latest += 1
            await tx.run(
                "UPDATE identity.session SET refresh_count = :n, refreshed_at = now(), ip = :ip,"
                "   refresh_attempt = :named"
                " WHERE id = :id",
                id=session_id, n=latest, ip=current_caller.get().ip, named=named,
            )  # fmt: skip
        elif number < latest - 1 or not row.again:
            await act_as(tx, row.user_id)
            await end_in(tx, row.user_id, session_id, "reused")
            await mails.queue(tx, "refresh_reused", row.email, device=row.device)
            return None
    return Tokens(keys().access_token(row.user_id, session_id), _refresh_token(session_id, latest))


async def act_as(tx: Tx, user_id: UUID) -> None:
    tx.user_id = user_id
    await tx.run("SELECT set_config('app.user_id', :user, true)", user=str(user_id))


async def who(db: Database, access: str) -> SignedIn | None:
    """Runs on every request, so ending a session takes effect at once."""
    read = keys().read_access_token(access)
    if read is None:
        return None
    async with db.transaction(Module.IDENTITY, org_id=None) as tx:
        row = await tx.one(
            "SELECT u.id, u.email, u.name, u.locale, u.time_zone, s.confirmed_at, s.strong,"
            "       s.own, s.through"
            " FROM identity.live_session s JOIN identity.user_account u ON u.id = s.user_id"
            " WHERE s.id = :id AND s.user_id = :user",
            id=read[1], user=read[0],
        )  # fmt: skip
    if row is None:
        return None
    user = User(id=row.id, email=row.email, name=row.name, locale=row.locale,
                time_zone=row.time_zone)  # fmt: skip
    return SignedIn(user, read[1], row.confirmed_at, row.strong, row.own, row.through)


def _came_through(org_id: UUID, org: Any, session: Any) -> bool:
    """Owners prove themselves to us: whoever runs the other system must not become one of them.
    Clients have nothing to do with it."""
    at = session.through.get(str(org_id))
    if at is None or org.sso_since is None or org.role in ("owner", "guest"):
        return False
    lasts = timedelta(seconds=org.max_session_secs) if org.max_session_secs else PASS_LASTS
    then = datetime.fromisoformat(at)
    return bool(then >= org.sso_since) and datetime.now(UTC) - then <= lasts


def need_of(org_id: UUID, org: Any, session: Any | None) -> Need | None:
    """The organization's own rules, checked against how this session signed in. `org` is a row
    with its settings and the membership, `session` a row or a `SignedIn`. None: an API key."""
    if org.status in ("suspended", "closing"):
        closed: Need = org.status
        return closed
    return _beside(org_id, org, session)


def _beside(org_id: UUID, org: Any, session: Any | None) -> Need | None:
    if org.status == "held":
        return "held"
    if org.locked_at is not None:
        return "locked"
    # Its own system sees to second factors
    if session is None or _came_through(org_id, org, session):
        return None
    may_come_through = org.sso_since is not None and org.role not in ("owner", "guest")
    if may_come_through and (org.require_sso or not session.own):
        return "single_sign_on"
    if not session.own:
        return "sign_in_again"
    if org.require_second_factor and not session.strong:
        return "second_factor"
    age = datetime.now(UTC) - session.confirmed_at
    if org.max_session_secs is not None and age > timedelta(seconds=org.max_session_secs):
        return "sign_in_again"
    return None


async def enter(db: Database, session_id: UUID, org_id: UUID) -> Entry | None:
    """The session's owner and their role in the organization. Runs on every request."""
    async with db.transaction(Module.IDENTITY, org_id=org_id) as tx:
        row = await tx.one(
            "SELECT s.user_id, s.strong, s.confirmed_at, s.own, s.through, m.role, m.extras,"
            "       m.locked_at, o.status, o.require_second_factor, o.max_session_secs,"
            "       o.sso_since, o.require_sso, o.members_create_projects,"
            "       o.plan, o.ends_at, o.agreed"
            " FROM identity.live_session s"
            " LEFT JOIN identity.membership m"
            "   ON m.org_id = :org AND m.user_id = s.user_id AND m.ended_at IS NULL"
            " LEFT JOIN identity.organization o"
            "   ON o.id = m.org_id AND o.status <> 'closed'"
            " WHERE s.id = :id",
            org=org_id, id=session_id,
        )  # fmt: skip
    if row is None:
        return None
    if row.role is None or row.status is None:
        return Entry(row.user_id, session_id, None, None, (), False, None)
    need = need_of(org_id, row, row)
    return Entry(
        row.user_id, session_id, row.role, need, tuple(row.extras), row.members_create_projects,
        Standing.of(row), _beside(org_id, row, row),
    )  # fmt: skip


# --- ending -----------------------------------------------------------------


async def end_in(tx: Tx, user_id: UUID, session_id: UUID, reason: EndReason) -> bool:
    ended = await tx.run(
        "UPDATE identity.session SET ended_at = now(), end_reason = :reason"
        " WHERE id = :id AND user_id = :user AND ended_at IS NULL",
        id=session_id, user=user_id, reason=reason,
    )  # fmt: skip
    if ended:
        await events.emit(
            tx, SESSION_ENDED, subject=session_id, key=user_id, data=EventData(version=1)
        )
        await audit_everywhere(
            tx, user_id, "session.ended", target=session_id, kind="session", reason=reason
        )
    return bool(ended)


async def end(db: Database, user_id: UUID, session_id: UUID, reason: EndReason) -> bool:
    async with db.transaction(Module.IDENTITY, org_id=None, user_id=user_id) as tx:
        return await end_in(tx, user_id, session_id, reason)


async def end_all(tx: Tx, user_id: UUID, reason: EndReason, *, keep: UUID | None = None) -> None:
    for row in await tx.all(
        "SELECT id FROM identity.session WHERE user_id = :user AND ended_at IS NULL"
        " AND id IS DISTINCT FROM CAST(:keep AS uuid)",
        user=user_id, keep=keep,
    ):  # fmt: skip
        await end_in(tx, user_id, row.id, reason)
    if reason == "reset":
        # Whoever had the account may have made keys with it
        for org in await tx.all(
            "SELECT org_id FROM identity.membership WHERE user_id = :user AND ended_at IS NULL",
            user=user_id,
        ):
            async with tx.within(org.org_id):
                await end_keys(tx, user_id)


async def end_keys(tx: Tx, user_id: UUID) -> None:
    """The API keys of this person in the organization `tx` is in."""
    await tx.run(
        "UPDATE identity.api_key SET ended_at = now()"
        " WHERE org_id = :org AND user_id = :user AND ended_at IS NULL",
        org=tx.org_id, user=user_id,
    )  # fmt: skip


async def of(db: Database, signed_in: SignedIn) -> list[SessionInfo]:
    async with db.transaction(Module.IDENTITY, org_id=None, user_id=signed_in.user.id) as tx:
        rows = await tx.all(
            "SELECT s.id, s.device, s.ip, s.started_at, s.refreshed_at AS last_used_at,"
            " s.id = :current AS current"
            " FROM identity.live_session s"
            " WHERE s.user_id = :user ORDER BY current DESC, s.refreshed_at DESC",
            user=signed_in.user.id, current=signed_in.session_id,
        )  # fmt: skip
    return [SessionInfo.model_validate(r, from_attributes=True) for r in rows]
