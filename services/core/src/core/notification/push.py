"""Pushes to phones, straight to Apple and to Google. Without keys for one, its phones get none."""

import hashlib
import json
from datetime import UTC, datetime, timedelta
from typing import Any, Literal
from uuid import UUID

import httpx
import jwt
from opentelemetry.instrumentation.utils import suppress_instrumentation
from pydantic import BaseModel

from core.identity.public import PushAddress
from core.kit.config import Settings
from core.kit.logs import log

Result = Literal["sent", "gone", "later", "refused", "off"]
# Apple wants the same one for at least 20 minutes, and takes none older than an hour
_APPLE_TOKEN = timedelta(minutes=40)
# For as long as a push is tried again
_REMEMBER = timedelta(hours=1)
_SCOPE = "https://www.googleapis.com/auth/firebase.messaging"


class Push(BaseModel):
    """What a locked phone shows. A newer one with the same id takes its place."""

    id: UUID
    title: str
    text: str
    # Where in the app it leads
    path: str


class _Kept(BaseModel):
    value: str
    until: datetime

    @property
    def good(self) -> bool:
        return datetime.now(UTC) < self.until


class Pusher:
    def __init__(self, s: Settings, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._s = s
        self._http = httpx.AsyncClient(http2=transport is None, timeout=10, transport=transport)
        self._account: dict[str, str] = json.loads(s.fcm_account) if s.fcm_account else {}
        self._apple: _Kept | None = None
        self._google: _Kept | None = None
        self._sent: dict[bytes, datetime] = {}

    async def close(self) -> None:
        await self._http.aclose()

    async def send(self, to: PushAddress, push: Push) -> Result:
        """Once to each phone, also when it is tried again because another phone failed."""
        now = datetime.now(UTC)
        self._sent = {k: at for k, at in self._sent.items() if at > now - _REMEMBER}
        mark = hashlib.sha256(
            f"{to.platform}\n{to.token}\n{push.model_dump_json()}".encode()
        ).digest()
        if mark in self._sent:
            return "sent"
        try:
            # Not traced: with Apple, the address of the phone is part of the link
            with suppress_instrumentation():
                result = await (self._to_apple if to.platform == "ios" else self._to_google)(
                    to, push
                )
        except httpx.HTTPError as e:
            log.warning("push failed", extra={"platform": to.platform, "why": type(e).__name__})
            return "later"
        if result == "sent":
            self._sent[mark] = now
        return result

    # --- Apple --------------------------------------------------------------

    def _apple_token(self) -> str:
        if self._apple is None or not self._apple.good:
            now = datetime.now(UTC)
            value = jwt.encode(
                {"iss": self._s.apns_team_id, "iat": now}, self._s.apns_key, "ES256",
                headers={"kid": self._s.apns_key_id},
            )  # fmt: skip
            self._apple = _Kept(value=value, until=now + _APPLE_TOKEN)
        return self._apple.value

    async def _to_apple(self, to: PushAddress, push: Push) -> Result:
        if not self._s.apns_key:
            return "off"
        base = self._s.apns_sandbox_url if to.sandbox else self._s.apns_url
        r = await self._http.post(
            f"{base}/3/device/{to.token}",
            headers={
                "authorization": f"bearer {self._apple_token()}", "apns-topic": self._s.apns_topic,
                "apns-push-type": "alert", "apns-collapse-id": str(push.id),
            },
            json={
                "aps": {"alert": {"title": push.title, "body": push.text}, "sound": "default",
                        "thread-id": push.title},
                "path": push.path,
            },
        )  # fmt: skip
        if r.status_code == 200:
            return "sent"
        reason = _json(r).get("reason", "")
        if r.status_code == 410 or reason == "BadDeviceToken":
            return "gone"
        self._apple = None if r.status_code == 403 else self._apple
        log.warning("push refused", extra={"platform": "ios", "status": r.status_code,
                                           "why": reason})  # fmt: skip
        return _again(r)

    # --- Google -------------------------------------------------------------

    async def _google_token(self) -> str:
        if self._google is None or not self._google.good:
            now = datetime.now(UTC)
            claims = {
                "iss": self._account["client_email"], "scope": _SCOPE, "iat": now,
                "aud": self._account["token_uri"], "exp": now + timedelta(hours=1),
            }  # fmt: skip
            r = await self._http.post(
                self._account["token_uri"],
                data={
                    "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
                    "assertion": jwt.encode(claims, self._account["private_key"], "RS256"),
                },
            )
            r.raise_for_status()
            found = r.json()
            self._google = _Kept(
                value=found["access_token"],
                until=now + timedelta(seconds=int(found["expires_in"]) - 60),
            )
        return self._google.value

    async def _to_google(self, to: PushAddress, push: Push) -> Result:
        if not self._account:
            return "off"
        r = await self._http.post(
            f"{self._s.fcm_url}/v1/projects/{self._account['project_id']}/messages:send",
            headers={"authorization": f"Bearer {await self._google_token()}"},
            json={
                "message": {
                    "token": to.token,
                    "notification": {"title": push.title, "body": push.text},
                    "data": {"path": push.path},
                    "android": {
                        "priority": "high", "collapse_key": str(push.id),
                        "notification": {"tag": str(push.id), "channel_id": "notices"},
                    },
                }
            },
        )  # fmt: skip
        if r.status_code == 200:
            return "sent"
        said = json.dumps(_json(r))
        nonsense = r.status_code == 400 and "registration token" in said
        if r.status_code == 404 or nonsense or "UNREGISTERED" in said:
            return "gone"
        self._google = None if r.status_code == 401 else self._google
        log.warning("push refused", extra={"platform": "android", "status": r.status_code})
        return _again(r)


def _again(r: httpx.Response) -> Result:
    """What is wrong with the message itself will not pass by waiting."""
    return "refused" if r.status_code in (400, 413) else "later"


def _json(r: httpx.Response) -> dict[str, Any]:
    try:
        found = r.json()
    except ValueError:
        return {}
    return found if isinstance(found, dict) else {}
