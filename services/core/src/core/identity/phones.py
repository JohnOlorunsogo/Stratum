"""The app on someone's phone.

It never sees how a person signs in. It opens our own page in the phone's browser with a hash of a
secret only it knows. Once signed in there, that page hands back a code, and the code opens a
session for whoever shows the secret (RFC 8252 and 7636).
"""

import base64
import hashlib
import secrets
from datetime import datetime, timedelta
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel, Field

from core.identity import flows, sessions
from core.identity.public import PushAddress, Recently, Session
from core.identity.sessions import Tokens
from core.kit.api import Body
from core.kit.db import Module, Tx
from core.kit.errors import Problem
from core.kit.keys import ACCESS_LENGTH
from core.kit.runtime import Run

router = APIRouter(prefix="/v1", tags=["phones"])

CODE_LASTS = timedelta(minutes=5)

Challenge = Annotated[
    str, Field(pattern=r"^[A-Za-z0-9_-]{43}$", description="base64url(sha256(verifier))")
]
Verifier = Annotated[str, Field(pattern=r"^[A-Za-z0-9_.~-]{43,128}$")]
Token = Annotated[str, Field(max_length=200)]


class AllowPhone(Body):
    challenge: Challenge


class PhoneCode(BaseModel):
    code: str


class OpenPhone(Body):
    code: Token
    verifier: Verifier
    device: Token | None = Field(default=None, description="From an earlier sign-in on this phone")


class PhoneTokens(BaseModel):
    """To keep in the phone's own safe place. `access` goes in the Authorization header."""

    access: str
    expires_in: int = Field(description="Seconds until `access` runs out")
    refresh: str = Field(description="Works once, then the new one counts")
    device: str | None


class Refresh(Body):
    refresh: Token
    attempt: UUID = Field(
        description="Random, and kept on the phone before asking. Repeat it if no reply came"
    )


def _view(t: Tokens) -> PhoneTokens:
    return PhoneTokens(
        access=t.access, expires_in=int(ACCESS_LENGTH.total_seconds()), refresh=t.refresh,
        device=t.device,
    )  # fmt: skip


@router.post("/auth/phone-codes", status_code=201, operation_id="allowPhone")
async def allow_phone(body: AllowPhone, me: Recently, run: Run) -> PhoneCode:
    """For the page the app opened. The person has just proven who they are."""
    async with run.db.transaction(Module.IDENTITY, org_id=None, user_id=me.user.id) as tx:
        await flows.cancel(tx, "phone", me.user.id)
        flow = await flows.begin(
            tx, "phone", user_id=me.user.id, lasts=CODE_LASTS, challenge=body.challenge,
            session=str(me.session_id),
        )  # fmt: skip
    return PhoneCode(code=flows.handle(flow))


def _matches(verifier: str, challenge: str) -> bool:
    digest = hashlib.sha256(verifier.encode()).digest()
    return secrets.compare_digest(base64.urlsafe_b64encode(digest).decode().rstrip("="), challenge)


@router.post("/auth/phone-sessions", status_code=201, operation_id="openPhoneSession")
async def open_phone_session(body: OpenPhone, run: Run) -> PhoneTokens:
    async with run.db.transaction(Module.IDENTITY, org_id=None) as tx:
        flow = await flows.resume(tx, "phone", body.code)
        assert flow.user_id is not None  # noqa: S101
        if _matches(body.verifier, flow.data["challenge"]):
            await flows.finish(tx, flow)
            # The session that allowed it must still stand, and this one is just as strong
            by = await tx.one(
                "SELECT methods, strong, confirmed_at FROM identity.live_session WHERE id = :id",
                id=UUID(flow.data["session"]),
            )
            if by is None:
                raise flows.expired()
            await sessions.act_as(tx, flow.user_id)
            return _view(
                await sessions.start(
                    tx, flow.user_id, by.methods, strong=by.strong, device=body.device,
                    phone=True, confirmed_at=by.confirmed_at,
                )
            )  # fmt: skip
        await flows.fail(tx, flow)
    raise Problem(401, "not_your_code", "This code was given to another app")


@router.post("/auth/phone-sessions/refresh", operation_id="refreshPhoneSession")
async def refresh_phone_session(body: Refresh, run: Run) -> PhoneTokens:
    tokens = await sessions.refresh(run.db, body.refresh, attempt=str(body.attempt))
    if tokens is None:
        raise Problem(401, "sign_in_required", "Sign in to continue")
    return _view(tokens)


# --- where to push to ---------------------------------------------------------


@router.put("/me/push-address", status_code=204, operation_id="setPushAddress")
async def set_push_address(body: PushAddress, me: Session, run: Run) -> None:
    """Notices go to this phone until its session ends."""
    async with run.db.transaction(Module.IDENTITY, org_id=None, user_id=me.user.id) as tx:
        await tx.run(
            "DELETE FROM identity.push_address"
            " WHERE platform = :platform AND token = :token AND session_id <> :id",
            platform=body.platform, token=body.token, id=me.session_id,
        )  # fmt: skip
        await tx.run(
            "INSERT INTO identity.push_address (session_id, user_id, platform, sandbox, token)"
            " VALUES (:id, :who, :platform, :sandbox, :token)"
            " ON CONFLICT (session_id) DO UPDATE SET platform = excluded.platform,"
            "   sandbox = excluded.sandbox, token = excluded.token, changed_at = now()",
            id=me.session_id, who=me.user.id, platform=body.platform, sandbox=body.sandbox,
            token=body.token,
        )  # fmt: skip


@router.delete("/me/push-address", status_code=204, operation_id="removePushAddress")
async def remove_push_address(me: Session, run: Run) -> None:
    async with run.db.transaction(Module.IDENTITY, org_id=None, user_id=me.user.id) as tx:
        await tx.run("DELETE FROM identity.push_address WHERE session_id = :id", id=me.session_id)


async def addresses(tx: Tx, user_id: UUID) -> list[PushAddress]:
    """The phones of someone whose sessions there may enter the organization now. A phone that
    could not open it must not show what goes on in it either."""
    rows = await tx.all(
        "SELECT p.platform, p.token, p.sandbox, s.strong, s.confirmed_at, m.locked_at, o.status,"
        "   o.require_second_factor, o.max_session_secs"
        " FROM identity.push_address p JOIN identity.live_session s ON s.id = p.session_id"
        " JOIN identity.membership m ON m.org_id = :org AND m.user_id = p.user_id"
        "   AND m.ended_at IS NULL"
        " JOIN identity.organization o ON o.id = m.org_id AND o.status IN ('active', 'held')"
        " WHERE p.user_id = :who",
        org=tx.org_id, who=user_id,
    )  # fmt: skip
    return [PushAddress(platform=r.platform, token=r.token, sandbox=r.sandbox)
            for r in rows if _enters(r)]  # fmt: skip


def _enters(r: Any) -> bool:
    confirmed: datetime = r.confirmed_at
    return (
        sessions.need_of(
            status=r.status, locked=r.locked_at is not None, strong=r.strong,
            confirmed_at=confirmed, require_second_factor=r.require_second_factor,
            max_session_secs=r.max_session_secs,
        )
        is None
    )  # fmt: skip
