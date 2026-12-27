"""SAML, which we do not speak ourselves.

Polis does: a server beside ours that checks what a company's system signed, and tells us as an
OpenID Connect provider would. Each organization's system is a client of its own there, so what one
of them signs is never taken for another.
"""

import base64
import json
import logging
from datetime import UTC, datetime
from typing import Any, ClassVar
from uuid import UUID

import httpx
import jwt
from pydantic import BaseModel

from core.identity.providers import Profile, Provider
from core.kit.config import settings
from core.kit.errors import Problem
from core.kit.outside import check

log = logging.getLogger(__name__)
# It lets one system belong to several of our organizations only when these differ by product
_TENANT = "stratum"


class SamlAddresses(BaseModel):
    """What the other system has to be told."""

    acs_url: str
    entity_id: str
    metadata_url: str


def addresses() -> SamlAddresses | None:
    """None where SAML is not on offer."""
    if not settings().offers_saml:
        return None
    at = settings().saml_public_url
    return SamlAddresses(
        acs_url=f"{at}/api/oauth/saml",
        entity_id=at,
        metadata_url=f"{at}/.well-known/sp-metadata",
    )


def back_to(org_id: UUID) -> str:
    """Where a company's system sends people back to. Each has an address of its own, so that one
    cannot have the answer of another delivered as if it were its own."""
    return f"{settings().web_url}/v1/auth/callback/sso/{org_id}"


class Bridge(Provider):
    algorithms: ClassVar = ["RS256"]

    def __init__(self, org_id: UUID, client_id: str, secret: str) -> None:
        super().__init__("sso", client_id, secret, settings().saml_public_url)
        self._org = org_id

    @property
    def redirect(self) -> str:
        return back_to(self._org)

    async def _load(self, *, again: bool = False) -> None:
        inside, public = settings().saml_url, settings().saml_public_url
        self._keys = jwt.PyJWKSet.from_dict(await self._get(f"{inside}/oauth/jwks"))
        self._about = {
            "issuer": public,
            "authorization_endpoint": f"{public}/api/oauth/authorize",
            "token_endpoint": f"{inside}/api/oauth/token",
        }

    def _prompt(self, *, fresh: bool) -> dict[str, str]:
        return {"forceAuthn": "true"} if fresh else {}

    def _read(self, claims: dict[str, Any]) -> Profile:
        def said(name: str, of: dict[str, Any] = claims) -> str:
            value = of.get(name)
            value = value[0] if isinstance(value, list) and value else value
            return value.strip() if isinstance(value, str) else ""

        subject = said("sub")
        if not 0 < len(subject) <= 500:
            raise ValueError("no usable id")
        # Many systems name people by their email address and say it nowhere else
        email = (said("email") or (subject if "@" in subject else "")).lower()
        raw = claims.get("raw")
        shown = "http://schemas.microsoft.com/identity/claims/displayname"
        name = f"{said('firstName')} {said('lastName')}".strip()
        if not name and isinstance(raw, dict):
            name = said("displayName", raw) or said(shown, raw)
        return Profile(subject, email or None, True, name[:200])


# --- telling Polis of a system ----------------------------------------------


class Connected(BaseModel):
    entity: str
    client_id: str
    secret: str
    certificate_until: datetime | None


def _refused() -> Problem:
    return Problem(
        422, "saml_metadata",
        "That is not the metadata of a SAML sign-in system, or it has no certificate or no"
        " https address to sign in at",
    )  # fmt: skip


async def _ask(method: str, **more: Any) -> httpx.Response:
    try:
        async with httpx.AsyncClient(timeout=10, trust_env=False) as http:
            reply = await http.request(
                method, f"{settings().saml_url}/api/v1/sso",
                headers={"authorization": f"Api-Key {settings().saml_key}"}, **more,
            )  # fmt: skip
        if reply.status_code in (401, 403, 404, 502, 503):
            raise httpx.HTTPStatusError("refused", request=reply.request, response=reply)
    except httpx.HTTPError as e:
        log.warning("polis did not do it", extra={"error": type(e).__name__})
        raise Problem(502, "saml_down", "SAML cannot be set up right now. Try again soon") from e
    return reply


async def connect(org_id: UUID, metadata: str) -> Connected:
    """The same system again keeps its client id and secret, and takes on the new certificate."""
    back = back_to(org_id)
    reply = await _ask(
        "POST",
        data={
            "tenant": _TENANT, "product": str(org_id), "name": "Stratum",
            "encodedRawMetadata": base64.b64encode(metadata.encode()).decode(),
            "defaultRedirectUrl": back, "redirectUrl": json.dumps([back]),
        },
    )  # fmt: skip
    if reply.status_code != 200:
        raise _refused()
    made = reply.json()
    about = made["idpMetadata"]
    try:
        for url in filter(None, (about["sso"].get("redirectUrl"), about["sso"].get("postUrl"))):
            check(url)
        if not (about.get("publicKey") or about.get("thumbprint")):
            raise ValueError("nothing to check signatures with")
        if not 0 < len(about["entityID"]) <= 2000:
            raise ValueError("no usable name")
    except ValueError as e:
        await forget(made["clientID"], made["clientSecret"])
        raise _refused() from e
    return Connected(
        entity=about["entityID"], client_id=made["clientID"], secret=made["clientSecret"],
        certificate_until=_moment(about.get("validTo")),
    )  # fmt: skip


def _moment(said: str | None) -> datetime | None:
    try:
        return datetime.strptime(said or "", "%b %d %H:%M:%S %Y GMT").replace(tzinfo=UTC)
    except ValueError:
        return None


async def forget(client_id: str, secret: str) -> None:
    """Best effort. Nobody but us knows the secret, so what stays behind opens nothing."""
    try:
        await _ask("DELETE", params={"clientID": client_id, "clientSecret": secret})
    except Problem:
        log.warning("a saml connection stayed behind", extra={"client": client_id})
