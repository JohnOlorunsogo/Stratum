"""People, and the ways they prove who they are."""

from dataclasses import dataclass
from datetime import datetime
from typing import Literal
from uuid import UUID, uuid7

from pydantic import BaseModel
from sqlalchemy.exc import IntegrityError

from core.identity import flows, mails, passwords, totp
from core.identity.sessions import (
    Method,
    act_as,
    audit_everywhere,
    clock,
    device_hash,
    end_all,
)
from core.kit import audit
from core.kit.caller import current_caller, device_name
from core.kit.db import Database, Module, Tx
from core.kit.errors import Problem, not_found
from core.kit.keys import keys

MethodKind = Literal["password", "totp", "passkey", "google", "microsoft"]
PROVIDERS = {"google": "Google", "microsoft": "Microsoft"}
_LABELS = {"password": "Password", "totp": "Authenticator app", "passkey": "Passkey", **PROVIDERS}


class MethodInfo(BaseModel):
    id: UUID
    kind: MethodKind
    name: str
    created_at: datetime
    last_used_at: datetime | None


class Methods(BaseModel):
    items: list[MethodInfo]
    recovery_codes_left: int


@dataclass
class New:
    """A way to sign in that has been proven, and only needs storing."""

    kind: MethodKind
    name: str = ""
    secret_hash: str | None = None
    totp_secret: bytes | None = None
    totp_step: int | None = None
    external_id: str | None = None
    public_key: bytes | None = None
    sign_count: int | None = None


async def create(tx: Tx, *, email: str, name: str, user_id: UUID | None = None) -> UUID:
    """The email must have been proven. From here on `tx` acts as the new person."""
    user_id = user_id or uuid7()
    try:
        await tx.run(
            "INSERT INTO identity.user_account (id, email, name) VALUES (:id, :email, :name)",
            id=user_id, email=email.lower(), name=name,
        )  # fmt: skip
    except IntegrityError as e:
        raise Problem(
            409, "already_registered", "There is already an account for this email"
        ) from e
    await act_as(tx, user_id)
    return user_id


async def id_for_email(tx: Tx, email: str) -> UUID | None:
    found: UUID | None = await tx.value(
        "SELECT id FROM identity.user_account WHERE email = :email AND deleted_at IS NULL",
        email=email.lower(),
    )
    return found


async def email_of(tx: Tx, user_id: UUID) -> str:
    return str(await tx.value("SELECT email FROM identity.user_account WHERE id = :id", id=user_id))


async def name_of(tx: Tx, user_id: UUID) -> str:
    return str(await tx.value("SELECT name FROM identity.user_account WHERE id = :id", id=user_id))


# --- storing methods --------------------------------------------------------


async def add_method(tx: Tx, user_id: UUID, new: New) -> None:
    """A second password, app or account at the same provider replaces the first."""
    if new.kind != "passkey":
        await tx.run(
            "DELETE FROM identity.credential WHERE user_id = :user AND kind = :kind",
            user=user_id, kind=new.kind,
        )  # fmt: skip
    sealed = keys().seal("totp", new.totp_secret, user_id) if new.totp_secret else None
    try:
        await tx.run(
            "INSERT INTO identity.credential (user_id, kind, name, secret_hash, sealed_secret,"
            " last_step, external_id, public_key, sign_count) VALUES (:user, :kind, :name, :hash,"
            " :sealed, :step, :external, :public, :count)",
            user=user_id, kind=new.kind, name=new.name or _LABELS[new.kind], hash=new.secret_hash,
            sealed=sealed, step=new.totp_step, external=new.external_id, public=new.public_key,
            count=new.sign_count,
        )  # fmt: skip
    except IntegrityError as e:
        raise Problem(409, "method_in_use", "That is already used by another account") from e


async def announce_change(tx: Tx, user_id: UUID, action: audit.Action, kind: str) -> None:
    """Tell the person by email, and their organizations' audit logs."""
    what = {
        "method.added": f"{_LABELS.get(kind, kind)} set up",
        "method.removed": f"{_LABELS.get(kind, kind)} removed",
        "recovery_codes.created": "New recovery codes made",
    }[action]
    await mails.queue(
        tx, "methods_changed", await email_of(tx, user_id), what=what, at=clock(),
        device=device_name(current_caller.get().agent),
    )  # fmt: skip
    await audit_everywhere(tx, user_id, action, method=kind)


async def methods_of(tx: Tx, user_id: UUID) -> Methods:
    rows = await tx.all(
        "SELECT id, kind, name, created_at, last_used_at FROM identity.credential"
        " WHERE user_id = :user ORDER BY created_at, id",
        user=user_id,
    )
    left = await tx.value(
        "SELECT count(*) FROM identity.recovery_code WHERE user_id = :user AND used_at IS NULL",
        user=user_id,
    )
    return Methods(
        items=[
            MethodInfo(id=r.id, kind=r.kind, name=r.name or _LABELS[r.kind],
                       created_at=r.created_at, last_used_at=r.last_used_at)
            for r in rows
        ],
        recovery_codes_left=left,
    )  # fmt: skip


async def passkeys_of(tx: Tx, user_id: UUID) -> list[str]:
    rows = await tx.all(
        "SELECT external_id FROM identity.credential WHERE user_id = :user AND kind = 'passkey'",
        user=user_id,
    )
    return [r.external_id for r in rows]


async def has_second_factor(tx: Tx, user_id: UUID) -> bool:
    return bool(
        await tx.value(
            "SELECT EXISTS (SELECT FROM identity.credential"
            "  WHERE user_id = :user AND kind IN ('passkey', 'totp'))"
            " OR EXISTS (SELECT FROM identity.recovery_code"
            "  WHERE user_id = :user AND used_at IS NULL)",
            user=user_id,
        )
    )


async def knows_device(tx: Tx, email: str, token: str | None) -> bool:
    """Whether this browser has signed this person in before."""
    return bool(
        await tx.value(
            "SELECT EXISTS (SELECT FROM identity.device d JOIN identity.user_account u"
            " ON u.id = d.user_id WHERE u.email = :email AND d.token_hash = :hash)",
            email=email.lower(), hash=device_hash(token),
        )
    )  # fmt: skip


async def remove_method(tx: Tx, user_id: UUID, method_id: UUID) -> None:
    # Locks the person's methods, so two removals cannot leave them with none
    rows = await tx.all(
        "SELECT id, kind FROM identity.credential WHERE user_id = :user FOR UPDATE", user=user_id
    )
    gone = next((r for r in rows if r.id == method_id), None)
    if gone is None:
        raise not_found()
    left = {r.kind for r in rows if r.id != method_id}
    if gone.kind == "totp" and "password" in left:
        raise Problem(
            409, "password_needs_code", "Your password needs this. Remove the password first"
        )
    if not left - {"totp"}:
        raise Problem(409, "last_method", "This is your only way to sign in. Add another first")
    await flows.cancel_all(tx, user_id)
    await tx.run("DELETE FROM identity.credential WHERE id = :id", id=method_id)
    await announce_change(tx, user_id, "method.removed", gone.kind)


async def forget_methods(tx: Tx, user_id: UUID) -> None:
    await flows.cancel_all(tx, user_id)
    await tx.run("DELETE FROM identity.credential WHERE user_id = :user", user=user_id)
    await tx.run("DELETE FROM identity.recovery_code WHERE user_id = :user", user=user_id)
    await tx.run("DELETE FROM identity.device WHERE user_id = :user", user=user_id)
    await end_all(tx, user_id, "reset")


# --- checking ---------------------------------------------------------------


async def check_password(db: Database, email: str, password: str) -> UUID | None:
    async with db.transaction(Module.IDENTITY, org_id=None) as tx:
        row = await tx.one(
            "SELECT u.id, c.secret_hash FROM identity.user_account u JOIN identity.credential c"
            " ON c.user_id = u.id AND c.kind = 'password'"
            " WHERE u.email = :email AND u.deleted_at IS NULL",
            email=email.lower(),
        )
    # Slow on purpose, so not while holding a database connection
    if not await passwords.matches(row.secret_hash if row else None, password) or row is None:
        return None
    return UUID(str(row.id))


async def check_code(tx: Tx, user_id: UUID, typed: str) -> Method | None:
    """An app code or a recovery code. Either works once."""
    typed = totp.plain(typed)
    if len(typed) == 6 and typed.isascii() and typed.isdigit():
        row = await tx.one(
            "SELECT id, sealed_secret, last_step FROM identity.credential"
            " WHERE user_id = :user AND kind = 'totp' FOR UPDATE",
            user=user_id,
        )
        if row is None:
            return None
        secret = keys().unseal("totp", row.sealed_secret, user_id)
        step = totp.matching_step(secret, typed, row.last_step)
        if step is None:
            return None
        await tx.run(
            "UPDATE identity.credential SET last_step = :step, last_used_at = now()"
            " WHERE id = :id",
            step=step, id=row.id,
        )  # fmt: skip
        return "totp"
    used = await tx.run(
        "UPDATE identity.recovery_code SET used_at = now()"
        " WHERE user_id = :user AND code_hash = ANY(:hashes) AND used_at IS NULL",
        user=user_id, hashes=keys().digests("recovery", typed),
    )  # fmt: skip
    return "recovery_code" if used else None


async def new_recovery_codes(tx: Tx, user_id: UUID) -> list[str]:
    codes = totp.new_recovery_codes()
    await tx.run("DELETE FROM identity.recovery_code WHERE user_id = :user", user=user_id)
    for c in codes:
        await tx.run(
            "INSERT INTO identity.recovery_code (user_id, code_hash) VALUES (:user, :hash)",
            user=user_id, hash=keys().digest("recovery", totp.plain(c)),
        )  # fmt: skip
    return codes


async def touch(tx: Tx, user_id: UUID, kind: str) -> None:
    await tx.run(
        "UPDATE identity.credential SET last_used_at = now()"
        " WHERE user_id = :user AND kind = :kind",
        user=user_id, kind=kind,
    )  # fmt: skip
