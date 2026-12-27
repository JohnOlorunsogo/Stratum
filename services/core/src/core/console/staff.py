"""Operators: how one is made, signs in with a hardware key, and stops being one.

Making one takes a command on the server, so nobody becomes an operator through a browser.
"""

import base64
import hashlib
import json
import secrets
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Annotated, Any, Literal
from urllib.parse import urlsplit
from uuid import UUID, uuid7

import webauthn
from cryptography.hazmat.primitives.serialization import Encoding
from cryptography.x509 import load_pem_x509_certificates
from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
from webauthn.helpers import base64url_to_bytes, parse_attestation_object
from webauthn.helpers.exceptions import WebAuthnException
from webauthn.helpers.structs import (
    AttestationConveyancePreference,
    AttestationFormat,
    AuthenticatorAttachment,
    AuthenticatorSelectionCriteria,
    CredentialDeviceType,
    PublicKeyCredentialDescriptor,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)
from webauthn.registration.verify_registration_response import VerifiedRegistration

from core.console.store import Do, Kept, Store
from core.kit.api import Body
from core.kit.caller import current_caller
from core.kit.config import settings
from core.kit.errors import Problem, not_found
from core.kit.limits import Rule
from core.kit.runtime import Run

router = APIRouter(prefix="/api", tags=["staff"])

LASTS = timedelta(hours=1)
INVITED = timedelta(hours=24)
STEP = timedelta(minutes=5)
TRIES = Rule("console", 30, 300)

Reason = Annotated[str, Field(min_length=10, max_length=500)]
StepKind = Literal["invitation", "enrol", "sign_in"]


class Operator(BaseModel):
    id: UUID
    name: str
    email: str
    # When this hour is over. There is no way to make it longer
    until: datetime


class Step(BaseModel):
    step: str
    # What the browser asks the key for
    options: dict[str, Any]


class Invited(Body):
    token: str = Field(max_length=100)


class Answer(Body):
    step: str = Field(max_length=100)
    credential: dict[str, Any]


class Enrol(Answer):
    # Used up only here, so a window closed too soon costs nothing
    token: str = Field(max_length=100)


class Enter(Answer):
    # What brings them here today
    reason: Reason


def cookie() -> str:
    return "__Host-operator" if settings().secure_cookies else "operator"


def _hash(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _site() -> str:
    return urlsplit(settings().console_url).hostname or ""


def _expired() -> Problem:
    return Problem(410, "expired", "That took too long, or was already used")


def _refused() -> Problem:
    return Problem(401, "key_refused", "That key did not work")


async def _begin(
    do: Do, kind: StepKind, lasts: timedelta, *, staff: UUID | None = None,
    challenge: str | None = None,
) -> str:  # fmt: skip
    token = secrets.token_urlsafe(32)
    await do.run(
        "INSERT INTO operator.step (token_hash, kind, staff_id, challenge, expires_at)"
        " VALUES (:hash, :kind, :staff, :challenge, now() + :lasts)",
        hash=_hash(token), kind=kind, staff=staff, challenge=challenge, lasts=lasts,
    )  # fmt: skip
    return token


async def _use(do: Do, kind: StepKind, token: str) -> Any:
    """Works once."""
    row = await do.one(
        "UPDATE operator.step SET used_at = now() WHERE token_hash = :hash AND kind = :kind"
        " AND used_at IS NULL AND expires_at > now() RETURNING staff_id, challenge",
        hash=_hash(token), kind=kind,
    )  # fmt: skip
    if row is None:
        raise _expired()
    return row


_SIGNED = (AttestationFormat.PACKED, AttestationFormat.FIDO_U2F)


def _roots() -> list[bytes]:
    """The makers whose keys count. None are named where any key will do."""
    named = settings().console_key_roots
    if not named:
        return []
    pem = Path(named).read_bytes()
    return [c.public_bytes(Encoding.PEM) for c in load_pem_x509_certificates(pem)]


def _from_a_maker(seen: VerifiedRegistration) -> bool:
    """A key can also sign for itself, or say nothing at all. The library lets both pass."""
    said = parse_attestation_object(seen.attestation_object)
    return said.fmt in _SIGNED and bool(said.att_stmt.x5c)


# --- by command ---------------------------------------------------------------


async def invite(store: Store, email: str, name: str) -> str:
    """Also for someone who is an operator and lost their key. Returns the link."""
    async with store.begin() as do:
        row = await do.one(
            "SELECT id FROM operator.staff WHERE lower(email) = lower(:email)"
            " AND ended_at IS NULL FOR UPDATE",
            email=email,
        )
        staff_id = row.id if row else uuid7()
        await _no_open_links(do, staff_id)
        if row is None:
            await do.run(
                "INSERT INTO operator.staff (id, name, email) VALUES (:id, :name, :email)",
                id=staff_id, name=name, email=email,
            )  # fmt: skip
        token = await _begin(do, "invitation", INVITED, staff=staff_id)
        await do.write_down(None, "operator.invited", who=email)
    # After the #, so it reaches no server log
    return f"{settings().console_url}/#/enrol/{token}"


async def _no_open_links(do: Do, staff_id: UUID) -> None:
    """An older link must not work beside a newer one, nor after a key was made."""
    await do.run(
        "UPDATE operator.step SET used_at = now() WHERE staff_id = :id AND used_at IS NULL",
        id=staff_id,
    )


async def end(store: Store, email: str) -> None:
    async with store.begin() as do:
        row = await do.one(
            "UPDATE operator.staff SET ended_at = now() WHERE lower(email) = lower(:email)"
            " AND ended_at IS NULL RETURNING id",
            email=email,
        )
        if row is None:
            raise not_found()
        await _end_all(do, row.id)
        await _no_open_links(do, row.id)
        await do.write_down(None, "operator.ended", who=email)


async def _end_all(do: Do, staff_id: UUID) -> None:
    for table in ("key", "session"):
        await do.run(
            f"UPDATE operator.{table} SET ended_at = now()"  # noqa: S608
            " WHERE staff_id = :id AND ended_at IS NULL",
            id=staff_id,
        )


async def listed(store: Store) -> list[Any]:
    async with store.begin() as do:
        return list(
            await do.all(
                "SELECT s.name, s.email, s.created_at, max(k.last_used_at) AS seen_at,"
                " count(k.id) AS keys FROM operator.staff s"
                " LEFT JOIN operator.key k ON k.staff_id = s.id AND k.ended_at IS NULL"
                " WHERE s.ended_at IS NULL GROUP BY s.id ORDER BY s.created_at"
            )
        )


# --- in the browser -----------------------------------------------------------


async def _operator(request: Request, store: Kept) -> Operator:
    """On every request, so ending someone works at once."""
    token = request.cookies.get(cookie())
    async with store.begin() as do:
        row = token and await do.one(
            "SELECT p.id, p.name, p.email, s.expires_at FROM operator.session s"
            " JOIN operator.staff p ON p.id = s.staff_id AND p.ended_at IS NULL"
            " WHERE s.token_hash = :hash AND s.ended_at IS NULL AND s.expires_at > now()",
            hash=_hash(token),
        )
    if not row:
        raise Problem(401, "sign_in_required", "Sign in first")
    return Operator(id=row.id, name=row.name, email=row.email, until=row.expires_at)


Me = Annotated[Operator, Depends(_operator)]


async def _slowly(run: Run) -> None:
    await run.limits.hit(TRIES, current_caller.get().network)


@router.post("/enrol", operation_id="beginEnrol", dependencies=[Depends(_slowly)])
async def begin_enrol(body: Invited, store: Kept) -> Step:
    async with store.begin() as do:
        found = await do.one(
            "SELECT staff_id FROM operator.step WHERE token_hash = :hash AND kind = 'invitation'"
            " AND used_at IS NULL AND expires_at > now()",
            hash=_hash(body.token),
        )
        if found is None:
            raise _expired()
        them = await do.one(
            "SELECT id, name, email FROM operator.staff WHERE id = :id AND ended_at IS NULL",
            id=found.staff_id,
        )
        if them is None:
            raise not_found()
        has = await do.all(
            "SELECT external_id FROM operator.key WHERE staff_id = :id AND ended_at IS NULL",
            id=them.id,
        )
        options = webauthn.generate_registration_options(
            rp_id=_site(), rp_name="Stratum operators", user_id=them.id.bytes,
            user_name=them.email, user_display_name=them.name,
            # Which maker the key is from, signed by that maker
            attestation=AttestationConveyancePreference.DIRECT if _roots() else
            AttestationConveyancePreference.NONE,
            authenticator_selection=AuthenticatorSelectionCriteria(
                authenticator_attachment=None if settings().console_takes_synced_keys
                else AuthenticatorAttachment.CROSS_PLATFORM,
                resident_key=ResidentKeyRequirement.REQUIRED,
                user_verification=UserVerificationRequirement.REQUIRED,
            ),
            exclude_credentials=[
                PublicKeyCredentialDescriptor(id=base64url_to_bytes(k.external_id)) for k in has
            ],
        )  # fmt: skip
        step = await _begin(do, "enrol", STEP, staff=them.id, challenge=_b64(options.challenge))
    return Step(step=step, options=json.loads(webauthn.options_to_json(options)))


@router.post("/enrol/key", operation_id="finishEnrol", status_code=204)
async def finish_enrol(body: Enrol, store: Kept, _: Annotated[None, Depends(_slowly)]) -> None:
    """Whoever enrols again has lost the key they had, so that one stops working."""
    async with store.begin() as do:
        invited = await _use(do, "invitation", body.token)
        found = await _use(do, "enrol", body.step)
        if invited.staff_id != found.staff_id:
            raise _expired()
        try:
            seen = webauthn.verify_registration_response(
                credential=body.credential,
                expected_challenge=base64url_to_bytes(found.challenge),
                expected_rp_id=_site(), expected_origin=settings().console_url,
                require_user_verification=True,
                pem_root_certs_bytes_by_fmt={f: _roots() for f in _SIGNED},
            )  # fmt: skip
        except (WebAuthnException, ValueError, KeyError, TypeError) as e:
            raise _refused() from e
        if _roots() and not _from_a_maker(seen):
            raise _refused()
        synced = seen.credential_device_type != CredentialDeviceType.SINGLE_DEVICE
        if synced and not settings().console_takes_synced_keys:
            raise Problem(
                422, "synced_key",
                "This key is copied to other devices. Use a hardware key, which never leaves it",
            )  # fmt: skip
        if not await do.one(
            "SELECT id FROM operator.staff WHERE id = :id AND ended_at IS NULL FOR UPDATE",
            id=found.staff_id,
        ):
            raise not_found()
        await _end_all(do, found.staff_id)
        await _no_open_links(do, found.staff_id)
        try:
            await do.run(
                "INSERT INTO operator.key (id, staff_id, external_id, public_key, sign_count)"
                " VALUES (:id, :staff, :external, :public, :count)",
                id=uuid7(), staff=found.staff_id, external=_b64(seen.credential_id),
                public=seen.credential_public_key, count=seen.sign_count,
            )  # fmt: skip
        except IntegrityError as e:
            raise _refused() from e
        await do.write_down(found.staff_id, "operator.enrolled")


@router.post("/sign-in", operation_id="beginSignIn", dependencies=[Depends(_slowly)])
async def begin_sign_in(store: Kept) -> Step:
    options = webauthn.generate_authentication_options(
        rp_id=_site(), user_verification=UserVerificationRequirement.REQUIRED
    )
    async with store.begin() as do:
        step = await _begin(do, "sign_in", STEP, challenge=_b64(options.challenge))
    return Step(step=step, options=json.loads(webauthn.options_to_json(options)))


@router.post("/sign-in/key", operation_id="finishSignIn", dependencies=[Depends(_slowly)])
async def finish_sign_in(body: Enter, response: Response, store: Kept) -> Operator:
    async with store.begin() as do:
        found = await _use(do, "sign_in", body.step)
        key = await do.one(
            "SELECT k.id, k.public_key, k.sign_count, s.id AS staff_id, s.name, s.email"
            " FROM operator.key k JOIN operator.staff s ON s.id = k.staff_id"
            "   AND s.ended_at IS NULL"
            " WHERE k.external_id = :id AND k.ended_at IS NULL FOR UPDATE OF k",
            id=str(body.credential.get("id", "")),
        )
        if key is None:
            raise _refused()
        try:
            seen = webauthn.verify_authentication_response(
                credential=body.credential,
                expected_challenge=base64url_to_bytes(found.challenge),
                expected_rp_id=_site(), expected_origin=settings().console_url,
                credential_public_key=key.public_key, credential_current_sign_count=key.sign_count,
                require_user_verification=True,
            )  # fmt: skip
        except (WebAuthnException, ValueError, KeyError, TypeError) as e:
            raise _refused() from e
        await do.run(
            "UPDATE operator.key SET sign_count = :n, last_used_at = now() WHERE id = :id",
            n=seen.new_sign_count, id=key.id,
        )  # fmt: skip
        token, until = secrets.token_urlsafe(32), datetime.now(UTC) + LASTS
        await do.run(
            "INSERT INTO operator.session (token_hash, staff_id, expires_at, ip)"
            " VALUES (:hash, :staff, :until, :ip)",
            hash=_hash(token), staff=key.staff_id, until=until, ip=current_caller.get().ip,
        )  # fmt: skip
        await do.write_down(key.staff_id, "operator.signed_in", reason=body.reason)
    response.set_cookie(
        cookie(), token, max_age=int(LASTS.total_seconds()), path="/", httponly=True,
        secure=settings().secure_cookies, samesite="strict",
    )  # fmt: skip
    return Operator(id=key.staff_id, name=key.name, email=key.email, until=until)


@router.get("/me", operation_id="getOperator")
async def me(operator: Me) -> Operator:
    return operator


@router.post("/sign-out", operation_id="signOut", status_code=204)
async def sign_out(operator: Me, request: Request, response: Response, store: Kept) -> None:
    async with store.begin() as do:
        await do.run(
            "UPDATE operator.session SET ended_at = now()"
            " WHERE token_hash = :hash AND staff_id = :id AND ended_at IS NULL",
            hash=_hash(request.cookies.get(cookie(), "")), id=operator.id,
        )  # fmt: skip
        await do.write_down(operator.id, "operator.signed_out")
    response.delete_cookie(cookie(), path="/", secure=settings().secure_cookies, httponly=True)
