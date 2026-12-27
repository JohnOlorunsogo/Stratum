"""API keys: a program acts for one person in one organization.

A key can never do more than its person can at that moment. It opens nothing about how people
sign in, who belongs, or what is paid: those ask for a session, and a key is none.
"""

import hashlib
import secrets
from datetime import datetime, timedelta
from uuid import UUID, uuid7

from pydantic import BaseModel

from core.identity import mails
from core.identity.organizations import ADMINS, org_of
from core.identity.sessions import Entry, clock, need_of
from core.kit import audit
from core.kit.caller import current_caller, device_name
from core.kit.db import Database, Module, Tx
from core.kit.errors import Problem, not_found
from core.kit.plans import Standing

MARK = "stm_"
MOST_KEYS = 20
MOST_DAYS = 365
# With a session these are allowed. They let someone in who is not in yet, which would outlive the
# key of whoever stole it
#
# The rest is about people, access and money, where changes ask for a session anyway
NOT_WITH_A_KEY = frozenset({
    "inviteClient", "withdrawInvitation", "withdrawClientInvitation",
    "getSingleSignOn", "getSupportAccess", "endSupport",
    "closeOrganization", "keepOrganization",
    "getOurPlan", "listOffers", "checkPayment",
    "listWholeExports", "removeWholeExport",
})  # fmt: skip
# Where members have to come through the organization's own system, a key works this long after its
# person last did. Whoever was shut out over there is shut out here by then
SEEN = timedelta(days=30)


class ApiKey(BaseModel):
    id: UUID
    name: str
    starts_with: str
    user_id: UUID
    user_name: str
    mine: bool
    may_write: bool
    created_at: datetime
    expires_at: datetime
    last_used_at: datetime | None
    last_ip: str | None


class NewKey(BaseModel):
    key: ApiKey
    # Never shown again
    secret: str


def is_key(token: str) -> bool:
    return token.startswith(MARK)


def _hash(token: str) -> bytes:
    # It is as long as a hash itself, so nothing slower is needed to protect it
    return hashlib.sha256(token.encode()).digest()


def refuse() -> Problem:
    return Problem(403, "not_with_a_key", "This cannot be done with an API key")


# --- keeping them -------------------------------------------------------------


async def every(tx: Tx, *, all_of_them: bool) -> list[ApiKey]:
    rows = await tx.all(
        "SELECT k.id, k.name, k.starts_with, k.user_id, u.name AS user_name,"
        "       k.user_id = :me AS mine, k.may_write, k.created_at, k.expires_at,"
        "       k.last_used_at, k.last_ip"
        " FROM identity.api_key k JOIN identity.user_account u ON u.id = k.user_id"
        " WHERE k.org_id = :org AND k.ended_at IS NULL AND k.expires_at > now()"
        "   AND (:all OR k.user_id = :me)"
        " ORDER BY mine DESC, lower(u.name), k.created_at DESC",
        org=org_of(tx), me=tx.user_id, all=all_of_them,
    )  # fmt: skip
    return [ApiKey.model_validate(r, from_attributes=True) for r in rows]


async def create(
    tx: Tx, name: str, days: int, *, may_write: bool, email: str, through_sso: bool
) -> NewKey:
    assert tx.user_id is not None  # noqa: S101
    # Two at once must not both see room, and someone being removed must not get one
    held = await tx.value(
        "SELECT true FROM identity.membership WHERE org_id = :org AND user_id = :me"
        " AND ended_at IS NULL AND locked_at IS NULL FOR UPDATE",
        org=org_of(tx), me=tx.user_id,
    )  # fmt: skip
    if not held:
        raise not_found()
    have = await every(tx, all_of_them=False)
    if len(have) >= MOST_KEYS:
        raise Problem(409, "too_many_keys", f"You have {MOST_KEYS} keys here. End one first")
    secret = MARK + secrets.token_urlsafe(32)
    key_id = uuid7()
    await tx.run(
        "INSERT INTO identity.api_key"
        " (org_id, id, user_id, name, starts_with, hash, may_write, expires_at, through_sso)"
        " VALUES (:org, :id, :me, :name, :start, :hash, :write, now() + :days, :sso)",
        org=org_of(tx), id=key_id, me=tx.user_id, name=name, start=secret[:10],
        hash=_hash(secret), write=may_write, days=timedelta(days=days),
        sso=through_sso,
    )  # fmt: skip
    await audit.record(
        tx, "api_key.created", target=key_id, kind="api_key",
        allows="write" if may_write else "read", days=str(days),
    )  # fmt: skip
    device = device_name(current_caller.get().agent)
    await mails.queue(tx, "api_key_created", email, device=device, at=clock())
    made = next(k for k in await every(tx, all_of_them=False) if k.id == key_id)
    return NewKey(key=made, secret=secret)


async def end(tx: Tx, key_id: UUID, role: str) -> None:
    """One's own, and for administrators anyone's."""
    whose = await tx.value(
        "UPDATE identity.api_key SET ended_at = now() WHERE org_id = :org AND id = :id"
        " AND ended_at IS NULL AND (:any OR user_id = :me) RETURNING user_id",
        org=org_of(tx), id=key_id, any=role in ADMINS, me=tx.user_id,
    )  # fmt: skip
    if whose is None:
        raise not_found()
    await audit.record(
        tx, "api_key.ended", target=key_id, kind="api_key",
        how="ended_by_user" if whose == tx.user_id else "removed",
    )  # fmt: skip


async def end_through_sso(tx: Tx) -> None:
    """The system that said who made these is no longer believed."""
    for r in await tx.all(
        "UPDATE identity.api_key SET ended_at = now() WHERE org_id = :org AND ended_at IS NULL"
        " AND through_sso RETURNING id",
        org=org_of(tx),
    ):
        await audit.record(tx, "api_key.ended", target=r.id, kind="api_key", how="removed")


# --- using one ----------------------------------------------------------------


async def enter(db: Database, token: str, org_id: UUID) -> tuple[Entry, str, bool] | None:
    """Like a session at the door of an organization, with the key's name and whether it may
    change things. None when it opens nothing here, whatever the reason."""
    async with db.transaction(Module.IDENTITY, org_id=org_id) as tx:
        r = await tx.one(
            "SELECT k.id, k.user_id, k.name, k.may_write, m.role, m.extras, m.locked_at, o.status,"
            "       o.members_create_projects, o.plan, o.ends_at, o.agreed, o.require_sso,"
            "       EXISTS (SELECT FROM identity.sso_person p WHERE p.org_id = k.org_id"
            "         AND p.user_id = k.user_id AND p.seen_at > now() - :seen) AS seen,"
            "       k.last_used_at IS NULL OR k.last_used_at < now() - interval '1 minute' AS stale"
            " FROM identity.api_key k"
            " JOIN identity.membership m ON m.org_id = k.org_id AND m.user_id = k.user_id"
            "   AND m.ended_at IS NULL AND m.role <> 'guest'"
            " JOIN identity.organization o ON o.id = k.org_id AND o.status <> 'closed'"
            " WHERE k.org_id = :org AND k.hash = :hash AND k.ended_at IS NULL"
            "   AND k.expires_at > now()",
            org=org_id, hash=_hash(token), seen=SEEN,
        )  # fmt: skip
        if r is None:
            return None
        if r.stale:
            await tx.run(
                "UPDATE identity.api_key SET last_used_at = now(), last_ip = :ip"
                " WHERE org_id = :org AND id = :id",
                org=org_id, id=r.id, ip=current_caller.get().ip,
            )  # fmt: skip
    # How its person signed in was checked when they made it
    need = need_of(org_id, r, None)
    if need is None and r.require_sso and r.role != "owner" and not r.seen:
        need = "single_sign_on"
    entry = Entry(
        r.user_id, r.id, r.role, need, tuple(r.extras), r.members_create_projects, Standing.of(r)
    )
    return entry, r.name, r.may_write


def allow(operation: str, method: str, *, may_write: bool) -> None:
    if operation in NOT_WITH_A_KEY:
        raise refuse()
    if method not in ("GET", "HEAD") and not may_write:
        raise Problem(403, "read_only_key", "This API key can only read")
