"""Sign-in with Google or Microsoft (OpenID Connect: code flow with PKCE and a nonce).

An account is matched on the provider's permanent id. An email from a provider is only a claim:
Microsoft lets an administrator write any address there.
"""

import base64
import hashlib
import secrets
import time
from dataclasses import dataclass
from typing import Any, ClassVar, Literal
from urllib.parse import urlencode

import httpx
import jwt

from core.kit.config import settings
from core.kit.errors import Problem
from core.kit.logs import log

ProviderName = Literal["google", "microsoft"]
NAMES: tuple[ProviderName, ...] = ("google", "microsoft")


@dataclass(frozen=True)
class Profile:
    external_id: str
    email: str | None
    # Only when the provider vouches for it and is known to check
    email_proven: bool
    name: str


PROBLEMS = (httpx.HTTPError, ValueError, KeyError, TimeoutError, jwt.PyJWTError)


def failed() -> Problem:
    return Problem(502, "provider_failed", "The sign-in provider did not answer as expected")


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def new_secrets() -> dict[str, str]:
    return {"nonce": secrets.token_urlsafe(24), "verifier": secrets.token_urlsafe(48)}


class Provider:
    algorithms: ClassVar = ["RS256"]

    def __init__(self, name: str, client_id: str, secret: str, issuer: str) -> None:
        self.name, self._id, self._secret, self._issuer = name, client_id, secret, issuer
        self._about: dict[str, Any] = {}
        self._keys: jwt.PyJWKSet | None = None
        self._loaded = 0.0

    @property
    def redirect(self) -> str:
        return f"{settings().web_url}/v1/auth/callback/{self.name}"

    async def _load(self, *, again: bool = False) -> None:
        age = time.monotonic() - self._loaded
        if self._keys and age < 3600 and not (again and age > 60):
            return
        about = await self._get(f"{self._issuer.rstrip('/')}/.well-known/openid-configuration")
        found = await self._get(about["jwks_uri"])
        self._about, self._keys = about, jwt.PyJWKSet.from_dict(found)
        self._loaded = time.monotonic()

    async def _get(self, url: str) -> dict[str, Any]:
        async with httpx.AsyncClient(timeout=5) as http:
            found: dict[str, Any] = (await http.get(url)).raise_for_status().json()
        return found

    async def _trade(self, form: dict[str, str]) -> dict[str, Any]:
        """The code for a token."""
        form |= {"client_id": self._id, "client_secret": self._secret}
        async with httpx.AsyncClient(timeout=10) as http:
            reply = await http.post(self._about["token_endpoint"], data=form)
        found: dict[str, Any] = reply.raise_for_status().json()
        return found

    def _prompt(self, *, fresh: bool) -> dict[str, str]:
        # Google has no way to ask for the password again; Microsoft does
        return {"prompt": "login" if fresh and self.name == "microsoft" else "select_account"}

    async def address(self, state: str, nonce: str, verifier: str, *, fresh: bool) -> str:
        """Where to send the browser."""
        try:
            await self._load()
        except PROBLEMS as e:
            raise failed() from e
        query = {
            "client_id": self._id,
            "redirect_uri": self.redirect,
            "response_type": "code",
            "scope": "openid email profile",
            "state": state,
            "nonce": nonce,
            "code_challenge": _b64(hashlib.sha256(verifier.encode()).digest()),
            "code_challenge_method": "S256",
            **self._prompt(fresh=fresh),
        }
        return f"{self._about['authorization_endpoint']}?{urlencode(query)}"

    async def profile(self, code: str, nonce: str, verifier: str) -> Profile:
        try:
            await self._load()
            answer = await self._trade(
                {
                    "grant_type": "authorization_code",
                    "code": code,
                    "redirect_uri": self.redirect,
                    "code_verifier": verifier,
                }
            )
            claims = await self._claims(answer["id_token"])
            if not secrets.compare_digest(str(claims.get("nonce", "")), nonce):
                raise ValueError("the nonce is not ours")
            return self._read(claims)
        except PROBLEMS as e:
            # The kind of error only: messages may hold parts of the token
            log.warning("provider sign-in failed", extra={"provider": self.name,
                                                          "error": type(e).__name__})  # fmt: skip
            raise failed() from e

    async def _claims(self, token: str) -> dict[str, Any]:
        kid = jwt.get_unverified_header(token).get("kid")
        assert self._keys is not None  # noqa: S101
        key = next((k for k in self._keys.keys if k.key_id == kid), None)
        if key is None:
            await self._load(again=True)  # They changed their keys since we last looked
            key = next((k for k in self._keys.keys if k.key_id == kid), None)
        if key is None:
            raise ValueError("signed with an unknown key")
        claims: dict[str, Any] = jwt.decode(
            token,
            key.key,
            algorithms=self.algorithms,
            audience=self._id,
            leeway=60,
            options={"require": ["exp", "iat", "aud", "iss", "sub"]},
        )
        # Microsoft's shared address writes {tenantid} where each token has its own
        expected = str(self._about["issuer"]).replace("{tenantid}", str(claims.get("tid", "")))
        if claims["iss"] != expected:
            raise ValueError("issued by someone else")
        return claims

    def _read(self, claims: dict[str, Any]) -> Profile:
        email = str(claims.get("email") or "").lower() or None
        name = str(claims.get("name") or "").strip()[:200]
        if self.name == "microsoft":
            return Profile(f"{claims['tid']}.{claims['oid']}", email, False, name)
        # Google answers for addresses it runs itself. Any other was checked once, long ago perhaps
        domain = (email or "").rpartition("@")[2]
        runs_it = (
            domain in ("gmail.com", "googlemail.com") or str(claims.get("hd", "")).lower() == domain
        )
        proven = bool(domain) and runs_it and claims.get("email_verified") is True
        return Profile(str(claims["sub"]), email, proven, name)


_made: dict[tuple[str, ...], Provider] = {}


def enabled() -> dict[ProviderName, Provider]:
    s = settings()
    found: dict[ProviderName, Provider] = {}
    for name, *values in (
        ("google", s.google_client_id, s.google_client_secret, s.google_issuer),
        ("microsoft", s.microsoft_client_id, s.microsoft_client_secret, s.microsoft_issuer),
    ):
        if values[0] and values[1]:
            key = (name, *values)
            _made.setdefault(key, Provider(name, *values))
            found[name] = _made[key]  # type: ignore[index]
    return found


def get(name: str) -> Provider:
    provider = enabled().get(name)  # type: ignore[call-overload]
    if provider is None:
        raise Problem(404, "not_found", "Not found")
    return provider  # type: ignore[no-any-return]
