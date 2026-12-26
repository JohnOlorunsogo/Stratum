"""Users, sessions, organizations and memberships."""

import asyncio
import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import UUID, uuid7

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from pydantic import BaseModel
from sqlalchemy import text

from core.kit import events
from core.kit.authz import Authz, Grant
from core.kit.db import Database, Module, Tx
from core.kit.events import Envelope, EventData, Reader

OrgRole = Literal["owner", "administrator", "member", "guest"]
Extra = Literal["finance", "billing", "auditor"]

ORG_CREATED = events.define("identity.organization.created", "identity.events", EventData)
MEMBER_ADDED = events.define("identity.membership.added", "identity.events", EventData)
MEMBER_ENDED = events.define("identity.membership.ended", "identity.events", EventData)

SESSION_LENGTH = timedelta(hours=12)
_hasher = PasswordHasher()
# Checked when the email is unknown, so the reply takes as long as for a real account
_NO_ACCOUNT = _hasher.hash(secrets.token_hex(16))


class User(BaseModel):
    id: UUID
    email: str
    name: str
    locale: str
    time_zone: str


class Organization(BaseModel):
    id: UUID
    name: str
    role: OrgRole


class Member(BaseModel):
    user_id: UUID
    name: str
    role: OrgRole


# --- sessions ---------------------------------------------------------------


def _token_hash(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


async def sign_in_with_password(db: Database, email: str, password: str) -> str | None:
    """Development only until Phase 1. Returns a session token."""
    async with db.transaction(Module.IDENTITY, org_id=None) as tx:
        row = (
            await tx.conn.execute(
                text(
                    "SELECT u.id, c.secret_hash FROM identity.user_account u"
                    " JOIN identity.credential c ON c.user_id = u.id AND c.kind = 'password'"
                    " WHERE u.email = :email AND u.deleted_at IS NULL"
                ),
                {"email": email.lower()},
            )
        ).one_or_none()
    try:
        await asyncio.to_thread(_hasher.verify, row.secret_hash if row else _NO_ACCOUNT, password)
    except VerificationError:
        return None
    if row is None:
        return None
    token = secrets.token_urlsafe(32)
    async with db.transaction(Module.IDENTITY, org_id=None, user_id=row.id) as tx:
        await tx.conn.execute(
            text(
                "INSERT INTO identity.session (user_id, token_hash, expires_at)"
                " VALUES (:user, :hash, :expires)"
            ),
            {
                "user": row.id,
                "hash": _token_hash(token),
                "expires": datetime.now(UTC) + SESSION_LENGTH,
            },
        )
    return token


async def user_for_session(db: Database, token: str) -> User | None:
    async with db.transaction(Module.IDENTITY, org_id=None) as tx:
        row = (
            await tx.conn.execute(
                text(
                    "SELECT u.id, u.email, u.name, u.locale, u.time_zone FROM identity.session s"
                    " JOIN identity.user_account u ON u.id = s.user_id AND u.deleted_at IS NULL"
                    " WHERE s.token_hash = :hash AND s.ended_at IS NULL AND s.expires_at > now()"
                ),
                {"hash": _token_hash(token)},
            )
        ).one_or_none()
    return User.model_validate(row, from_attributes=True) if row else None


async def end_session(db: Database, token: str) -> None:
    async with db.transaction(Module.IDENTITY, org_id=None) as tx:
        await tx.conn.execute(
            text(
                "UPDATE identity.session SET ended_at = now()"
                " WHERE token_hash = :hash AND ended_at IS NULL"
            ),
            {"hash": _token_hash(token)},
        )


# --- organizations ----------------------------------------------------------


async def organizations_of(db: Database, user_id: UUID) -> list[Organization]:
    async with db.transaction(Module.IDENTITY, org_id=None, user_id=user_id) as tx:
        rows = await tx.conn.execute(
            text(
                "SELECT o.id, o.name, m.role FROM identity.membership m"
                " JOIN identity.organization o ON o.id = m.org_id"
                " WHERE m.user_id = :user AND m.ended_at IS NULL AND o.status = 'active'"
                " ORDER BY o.name, o.id"
            ),
            {"user": user_id},
        )
        return [Organization.model_validate(r, from_attributes=True) for r in rows]


async def member_for_session(
    db: Database, token: str, org_id: UUID
) -> tuple[UUID, OrgRole | None] | None:
    """Who the session belongs to, and their role in the organization if they are a member.

    Runs on every request, so ending a session or a membership takes effect at once.
    """
    async with db.transaction(Module.IDENTITY, org_id=org_id) as tx:
        row = (
            await tx.conn.execute(
                text(
                    "SELECT u.id, CASE WHEN o.status = 'active' THEN m.role END AS role"
                    " FROM identity.session s"
                    " JOIN identity.user_account u ON u.id = s.user_id AND u.deleted_at IS NULL"
                    " LEFT JOIN identity.membership m"
                    "   ON m.org_id = :org AND m.user_id = u.id AND m.ended_at IS NULL"
                    " LEFT JOIN identity.organization o ON o.id = m.org_id"
                    " WHERE s.token_hash = :hash AND s.ended_at IS NULL AND s.expires_at > now()"
                ),
                {"org": org_id, "hash": _token_hash(token)},
            )
        ).one_or_none()
    return (row.id, row.role) if row else None


async def members(db: Database, org_id: UUID, user_id: UUID) -> list[Member]:
    async with db.transaction(Module.IDENTITY, org_id=org_id, user_id=user_id) as tx:
        rows = await tx.conn.execute(
            text(
                "SELECT m.user_id, u.name, m.role FROM identity.membership m"
                " JOIN identity.user_account u ON u.id = m.user_id"
                " WHERE m.org_id = :org AND m.ended_at IS NULL ORDER BY u.name, u.id LIMIT 200"
            ),
            {"org": org_id},
        )
        return [Member.model_validate(r, from_attributes=True) for r in rows]


async def create_user(db: Database, *, email: str, name: str, password: str) -> UUID:
    secret = await asyncio.to_thread(_hasher.hash, password)
    async with db.transaction(Module.IDENTITY, org_id=None) as tx:
        user_id: UUID = (
            await tx.conn.execute(
                text(
                    "INSERT INTO identity.user_account (email, name) VALUES (:email, :name)"
                    " RETURNING id"
                ),
                {"email": email.lower(), "name": name},
            )
        ).scalar_one()
        await tx.conn.execute(
            text(
                "INSERT INTO identity.credential (user_id, kind, secret_hash)"
                " VALUES (:user, 'password', :secret)"
            ),
            {"user": user_id, "secret": secret},
        )
    return user_id


async def create_organization(db: Database, authz: Authz, *, name: str, owner: UUID) -> UUID:
    org_id = uuid7()
    async with db.transaction(Module.IDENTITY, org_id=org_id, user_id=owner) as tx:
        await tx.conn.execute(
            text("INSERT INTO identity.organization (id, name) VALUES (:id, :name)"),
            {"id": org_id, "name": name},
        )
        await events.emit(tx, ORG_CREATED, subject=org_id, key=org_id, data=EventData(version=1))
        await _add_member(tx, authz, owner, "owner", ())
    return org_id


async def add_member(
    db: Database,
    authz: Authz,
    *,
    org_id: UUID,
    actor: UUID,
    user_id: UUID,
    role: OrgRole,
    extras: tuple[Extra, ...] = (),
) -> None:
    async with db.transaction(Module.IDENTITY, org_id=org_id, user_id=actor) as tx:
        await _add_member(tx, authz, user_id, role, extras)


async def _add_member(
    tx: Tx, authz: Authz, user_id: UUID, role: OrgRole, extras: tuple[Extra, ...]
) -> None:
    assert tx.org_id is not None  # noqa: S101
    org_id = tx.org_id
    version: int = (
        await tx.conn.execute(
            text(
                "INSERT INTO identity.membership (org_id, user_id, role, extras)"
                " VALUES (:org, :user, :role, :extras) ON CONFLICT (org_id, user_id) DO UPDATE"
                " SET role = excluded.role, extras = excluded.extras, ended_at = NULL,"
                "     version = membership.version + 1 RETURNING version"
            ),
            {"org": org_id, "user": user_id, "role": role, "extras": list(extras)},
        )
    ).scalar_one()
    await events.emit(
        tx, MEMBER_ADDED, subject=user_id, key=org_id, data=EventData(version=version)
    )
    tx.after_commit(
        lambda: _write_grants(authz, org_id, user_id, _grants(org_id, user_id, role, extras))
    )


async def end_membership(
    db: Database, authz: Authz, *, org_id: UUID, actor: UUID, user_id: UUID
) -> None:
    async with db.transaction(Module.IDENTITY, org_id=org_id, user_id=actor) as tx:
        version = await tx.conn.scalar(
            text(
                "UPDATE identity.membership SET ended_at = now(), version = version + 1"
                " WHERE org_id = :org AND user_id = :user AND ended_at IS NULL RETURNING version"
            ),
            {"org": org_id, "user": user_id},
        )
        if version is None:
            return
        await events.emit(
            tx, MEMBER_ENDED, subject=user_id, key=org_id, data=EventData(version=version)
        )
        tx.after_commit(lambda: _write_grants(authz, org_id, user_id, []))


# --- grants in the permission engine ----------------------------------------


def _grants(org_id: UUID, user_id: UUID, role: str, extras: tuple[str, ...]) -> list[Grant]:
    return [Grant(f"user:{user_id}", r, f"organization:{org_id}") for r in (role, *extras)]


async def _write_grants(authz: Authz, org_id: UUID, user_id: UUID, wanted: list[Grant]) -> None:
    await authz.replace_grants(f"organization:{org_id}", wanted, user=f"user:{user_id}")


class MembershipGrants(Reader):
    """Keeps the permission engine equal to the membership table, whatever happened before."""

    name = "identity.membership_grants"
    topics = ("identity.events",)
    module = Module.IDENTITY
    authz: Authz

    async def handle(self, tx: Tx, event: Envelope) -> None:
        if event.type not in (MEMBER_ADDED.name, MEMBER_ENDED.name):
            return
        user_id = UUID(event.subject)
        row = (
            await tx.conn.execute(
                text(
                    "SELECT role, extras FROM identity.membership"
                    " WHERE org_id = :org AND user_id = :user AND ended_at IS NULL"
                ),
                {"org": event.orgid, "user": user_id},
            )
        ).one_or_none()
        wanted = _grants(event.orgid, user_id, row.role, tuple(row.extras)) if row else []
        await _write_grants(self.authz, event.orgid, user_id, wanted)
