"""Passkeys. The browser and the device do the work; this checks what they say."""

import base64
import json
from typing import Any
from urllib.parse import urlsplit
from uuid import UUID

import webauthn
from sqlalchemy import Row
from webauthn.helpers import base64url_to_bytes
from webauthn.helpers.exceptions import WebAuthnException
from webauthn.helpers.structs import (
    AuthenticatorSelectionCriteria,
    PublicKeyCredentialDescriptor,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)

from core.identity import flows
from core.identity.flows import Flow
from core.kit.config import settings
from core.kit.db import Tx
from core.kit.errors import Problem


def _site() -> str:
    return urlsplit(settings().web_url).hostname or ""


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def refused() -> Problem:
    return Problem(401, "passkey_refused", "That passkey did not work")


async def offer_new(
    tx: Tx, *, email: str, name: str, account: UUID, user_id: UUID | None, existing: list[str]
) -> tuple[Flow, dict[str, Any]]:
    """`account` is the id the passkey will name: the person's, or the one they are about to get."""
    options = webauthn.generate_registration_options(
        rp_id=_site(),
        rp_name="Stratum",
        user_id=account.bytes,
        user_name=email,
        user_display_name=name or email,
        authenticator_selection=AuthenticatorSelectionCriteria(
            # Kept on the device, so signing in needs no email, and always checks the person
            resident_key=ResidentKeyRequirement.REQUIRED,
            user_verification=UserVerificationRequirement.REQUIRED,
        ),
        exclude_credentials=[
            PublicKeyCredentialDescriptor(id=base64url_to_bytes(e)) for e in existing
        ],
    )
    flow = await flows.begin(
        tx, "passkey_new", user_id=user_id, challenge=_b64(options.challenge), account=str(account)
    )
    return flow, json.loads(webauthn.options_to_json(options))


def check_new(flow: Flow, credential: dict[str, Any]) -> tuple[str, bytes, int]:
    try:
        seen = webauthn.verify_registration_response(
            credential=credential,
            expected_challenge=base64url_to_bytes(flow.data["challenge"]),
            expected_rp_id=_site(),
            expected_origin=settings().web_origins,
            require_user_verification=True,
        )
    except (WebAuthnException, ValueError, KeyError, TypeError) as e:
        raise refused() from e
    return _b64(seen.credential_id), seen.credential_public_key, seen.sign_count


async def offer_use(tx: Tx) -> tuple[Flow, dict[str, Any]]:
    options = webauthn.generate_authentication_options(
        rp_id=_site(), user_verification=UserVerificationRequirement.REQUIRED
    )
    flow = await flows.begin(tx, "passkey_use", challenge=_b64(options.challenge))
    return flow, json.loads(webauthn.options_to_json(options))


async def owner(tx: Tx, credential: dict[str, Any]) -> Row[Any] | None:
    """The stored passkey this answer claims to come from. Nothing is proven yet."""
    return await tx.one(
        "SELECT c.id, c.user_id, c.public_key, c.sign_count FROM identity.credential c"
        " JOIN identity.user_account u ON u.id = c.user_id AND u.deleted_at IS NULL"
        " WHERE c.kind = 'passkey' AND c.external_id = :id FOR UPDATE OF c",
        id=str(credential.get("id", "")),
    )


async def check_use(tx: Tx, flow: Flow, credential: dict[str, Any], row: Row[Any]) -> bool:
    try:
        seen = webauthn.verify_authentication_response(
            credential=credential,
            expected_challenge=base64url_to_bytes(flow.data["challenge"]),
            expected_rp_id=_site(),
            expected_origin=settings().web_origins,
            credential_public_key=row.public_key,
            # Synced passkeys always say 0. One that counts must count up, or it was copied.
            credential_current_sign_count=row.sign_count,
            require_user_verification=True,
        )
    except WebAuthnException, ValueError, KeyError, TypeError:
        return False
    await tx.run(
        "UPDATE identity.credential SET sign_count = :n, last_used_at = now() WHERE id = :id",
        n=seen.new_sign_count, id=row.id,
    )  # fmt: skip
    return True
