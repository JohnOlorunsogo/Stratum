"""The little we ask of Stripe. Cards are typed on Stripe's own pages and never reach us."""

import hashlib
import hmac
import time
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any, Literal
from uuid import UUID

import httpx
from pydantic import BaseModel

from core.kit.config import settings
from core.kit.errors import Problem
from core.kit.logs import log

Paid = Literal["team", "business"]
Every = Literal["month", "year"]
# What the answers below were written for. Stripe keeps old versions working
_VERSION = "2025-03-31.basil"
_FRESH = 300  # seconds a signed message is good for


class Refused(Problem):
    """Stripe understood and said no."""

    def __init__(self, why: str) -> None:
        super().__init__(
            502, "payment_refused", "The payment service refused this. Try again later"
        )
        self.why = why


class Subscription(BaseModel):
    id: str
    customer: str
    org_id: UUID | None
    status: str
    item: str
    price: str
    people: int
    by_invoice: bool
    renews_at: datetime
    # Set when it was cancelled, also while it still runs
    ends_at: datetime | None


def _moment(seconds: int) -> datetime:
    return datetime.fromtimestamp(seconds, UTC)


def _flat(value: Mapping[str, Any], within: str = "") -> dict[str, str]:
    """Stripe takes forms, with what is nested written as a[b][0]."""
    found: dict[str, str] = {}
    for key, v in value.items():
        name = f"{within}[{key}]" if within else key
        if isinstance(v, Mapping):
            found |= _flat(v, name)
        elif isinstance(v, list):
            found |= _flat({str(i): x for i, x in enumerate(v)}, name)
        elif v is not None:
            found[name] = str(v).lower() if isinstance(v, bool) else str(v)
    return found


def unavailable() -> Problem:
    return Problem(502, "payment_unavailable", "The payment service did not answer. Try again")


async def call(
    method: str, path: str, form: Mapping[str, Any] | None = None, *, once: str | None = None
) -> dict[str, Any]:
    """`once` names the attempt, so asking again does not do it twice."""
    s = settings()
    headers = {"Stripe-Version": _VERSION} | ({"Idempotency-Key": once} if once else {})
    data = _flat(form or {})
    try:
        async with httpx.AsyncClient(
            base_url=s.stripe_url, auth=(s.stripe_key, ""), timeout=15, headers=headers
        ) as http:
            reply = await http.request(
                method, f"/v1{path}",
                params=data if method == "GET" else None,
                data=None if method == "GET" else data,
            )  # fmt: skip
            body: dict[str, Any] = reply.json()
    except (httpx.HTTPError, ValueError) as e:
        log.warning("Stripe did not answer", extra={"path": path, "why": type(e).__name__})
        raise unavailable() from e
    if reply.status_code >= 500 or reply.status_code == 429:
        raise unavailable()
    if reply.status_code >= 400:
        code = str(body.get("error", {}).get("code") or body.get("error", {}).get("type"))
        # Never the message: it can repeat what someone typed
        log.warning("Stripe refused", extra={"path": path, "code": code})
        raise Refused(code)
    return body


def read(found: Mapping[str, Any]) -> Subscription:
    item = found["items"]["data"][0]
    named = (found.get("metadata") or {}).get("org_id")
    ends = found.get("ended_at") or found.get("cancel_at")
    if not ends and found.get("cancel_at_period_end"):
        ends = item["current_period_end"]
    return Subscription(
        id=found["id"], customer=found["customer"], org_id=named, status=found["status"],
        item=item["id"], price=item["price"]["id"], people=item["quantity"],
        by_invoice=found["collection_method"] == "send_invoice",
        renews_at=_moment(item["current_period_end"]), ends_at=_moment(ends) if ends else None,
    )  # fmt: skip


def signed(body: bytes, header: str) -> bool:
    """Whether Stripe sent this, just now."""
    parts = [p.partition("=") for p in header.split(",")]
    at = next((v for k, _, v in parts if k.strip() == "t"), "")
    if not at.isdigit() or abs(time.time() - int(at)) > _FRESH:
        return False
    secret = settings().stripe_webhook_secret.encode()
    good = hmac.new(secret, at.encode() + b"." + body, hashlib.sha256).hexdigest()
    sent = [v for k, _, v in parts if k.strip() == "v1" and v.isascii()]
    return any(hmac.compare_digest(good, v) for v in sent)
