"""Keeping what an organization has equal to what it pays for.

Stripe is right about payment, always. Whatever tells us that something changed, we ask Stripe how
it stands now, so messages may arrive late, twice or in any order.
"""

from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from core.identity.public import (
    MEMBER_ADDED,
    MEMBER_CHANGED,
    MEMBER_ENDED,
    head_count,
    set_plan,
    standing_of,
)
from core.kit.config import settings
from core.kit.db import Module, Tx
from core.kit.errors import Problem
from core.kit.events import Envelope, Reader
from core.kit.logs import log
from core.kit.plans import GRACE
from core.kit.runtime import Runtime
from core.platform import stripe
from core.platform.stripe import Every, Paid, Refused, Subscription

How = Literal["card", "invoice"]
# Has something to pay for. The others are over, or never began
LIVE = ("active", "trialing", "past_due", "unpaid")
_AT_ONCE = 20
_DAYS_TO_PAY = 30


class Bought(BaseModel):
    plan: Paid
    every: Every
    by_invoice: bool
    people: int
    renews_at: datetime
    # Set once it was cancelled
    ends_at: datetime | None
    failing: bool


class Price(BaseModel):
    plan: Paid
    every: Every
    # For one person, for the whole month or year
    amount: int
    currency: str


def _named(price: str) -> tuple[Paid, Every] | None:
    for name, reference in settings().stripe_prices.items():
        if reference == price:
            plan, _, every = name.partition("_")
            return plan, every  # type: ignore[return-value]
    return None


def _price_of(plan: Paid, every: Every) -> str:
    return settings().stripe_prices[f"{plan}_{every}"]


async def prices() -> list[Price]:
    found = []
    for name, reference in settings().stripe_prices.items():
        plan, _, every = name.partition("_")
        p = await stripe.call("GET", f"/prices/{reference}")
        found.append(
            Price(plan=plan, every=every, amount=p["unit_amount"], currency=p["currency"].upper())  # type: ignore[arg-type]
        )
    return found


# --- what we know -------------------------------------------------------------


async def _row(tx: Tx) -> Any:
    return await tx.one(
        "SELECT * FROM platform.subscription WHERE org_id = :org FOR UPDATE", org=tx.org_id
    )


async def bought(tx: Tx) -> Bought | None:
    r = await tx.one("SELECT * FROM platform.subscription WHERE org_id = :org", org=tx.org_id)
    if r is None or r.status not in LIVE:
        return None
    return Bought(
        plan=r.plan, every=r.every, by_invoice=r.by_invoice, people=r.people,
        renews_at=r.renews_at, ends_at=r.ends_at, failing=r.failing_since is not None,
    )  # fmt: skip


# --- following Stripe ---------------------------------------------------------


def _which(found: Sequence[Subscription]) -> Subscription | None:
    """The one that counts, when a customer had several. Stripe lists the newest first."""
    return next((s for s in found if s.status in LIVE), found[0] if found else None)


async def follow(run: Runtime, org_id: UUID) -> bool:
    """False when the organization never came to a payment page."""
    async with run.db.transaction(Module.PLATFORM, org_id=org_id) as tx:
        row = await _row(tx)
        if row is None:
            return False
        answer = await stripe.call(
            "GET", "/subscriptions", {"customer": row.customer, "status": "all", "limit": 10}
        )
        found = [stripe.read(s) for s in answer["data"]]
        if sum(s.status in LIVE for s in found) > 1:
            log.error("two subscriptions are paid for", extra={"organization": str(org_id)})
        now = _which(found)
        if now is None or now.status == "incomplete":
            await tx.run(
                "UPDATE platform.subscription SET looked_at = now() WHERE org_id = :org",
                org=org_id,
            )
            return True
        kind = _named(now.price)
        if kind is None:
            # Someone changed it by hand at Stripe, to a price we do not sell
            log.error("unknown price", extra={"organization": str(org_id), "price": now.price})
            return True
        failing = now.status in ("past_due", "unpaid")
        since = (row.failing_since or datetime.now(UTC)) if failing else None
        people, _ = await head_count(run, org_id)
        await tx.run(
            "UPDATE platform.subscription SET reference = :id, item = :item, status = :status,"
            "   plan = :plan, every = :every, by_invoice = :invoice, people = :people,"
            "   renews_at = :renews, ends_at = :ends, failing_since = :since,"
            "   people_due = :due, looked_at = now() WHERE org_id = :org",
            id=now.id, item=now.item, status=now.status, plan=kind[0], every=kind[1],
            invoice=now.by_invoice, people=now.people, renews=now.renews_at, ends=now.ends_at,
            since=since, due=now.status in LIVE and people != now.people, org=org_id,
        )  # fmt: skip
        ends = now.ends_at
        if since:
            ends = min(since + GRACE, ends or since + GRACE)
        elif now.status not in LIVE:
            ends = ends or datetime.now(UTC)
        # Within the lock, so an older answer never arrives last
        await set_plan(run, org_id, kind[0], ends, failing=failing and row.failing_since is None)
    return True


async def follow_again(relay_engine: AsyncEngine, run: Runtime) -> int:
    """A message from Stripe can be lost. Everyone is looked at once a day."""
    if not settings().sells:
        return 0
    orgs = await _due(relay_engine, "looked_at < now() - interval '1 day'")
    for org_id in orgs:
        await follow(run, org_id)
    return len(orgs)


async def _due(relay_engine: AsyncEngine, condition: str) -> list[UUID]:
    async with relay_engine.connect() as conn:
        rows = await conn.execute(
            text(f"SELECT org_id FROM platform.subscription WHERE {condition}"  # noqa: S608
                 " ORDER BY looked_at LIMIT :n"),
            {"n": _AT_ONCE},
        )  # fmt: skip
        return [r.org_id for r in rows]


# --- how many people ----------------------------------------------------------


class PeopleChange(Reader):
    """Who comes and goes changes what is paid."""

    name = "platform.people"
    topics = ("identity.events",)
    module = Module.PLATFORM

    async def handle(self, tx: Tx, event: Envelope) -> None:
        if event.type in (MEMBER_ADDED.name, MEMBER_CHANGED.name, MEMBER_ENDED.name):
            await tx.run(
                "UPDATE platform.subscription SET people_due = true"
                " WHERE org_id = :org AND status = ANY(:live)",
                org=event.orgid, live=list(LIVE),
            )  # fmt: skip


async def count_people(relay_engine: AsyncEngine, run: Runtime) -> int:
    if not settings().sells:
        return 0
    orgs = await _due(relay_engine, "people_due")
    for org_id in orgs:
        async with run.db.transaction(Module.PLATFORM, org_id=org_id) as tx:
            row = await _row(tx)
            people, _ = await head_count(run, org_id)
            if row.status in LIVE and row.people != people:
                await stripe.call(
                    "POST", f"/subscription_items/{row.item}",
                    {"quantity": people, "proration_behavior": "create_prorations"},
                )  # fmt: skip
            await tx.run(
                "UPDATE platform.subscription SET people = :n, people_due = false"
                " WHERE org_id = :org",
                n=people, org=org_id,
            )  # fmt: skip
    return len(orgs)


# --- buying -------------------------------------------------------------------


class Page(BaseModel):
    """Where to send the browser, or nothing when it is done already."""

    url: str | None


def _back(org_id: UUID, result: str) -> str:
    return f"{settings().web_url}/o/{org_id}/plan?{result}=1"


async def _customer(tx: Tx, name: str, email: str) -> Any:
    row = await _row(tx)
    if row is not None:
        return row
    made = await stripe.call(
        "POST", "/customers",
        {"name": name, "email": email, "metadata": {"org_id": str(tx.org_id)}},
        once=f"customer-{tx.org_id}-{sha256(f'{name} {email}'.encode()).hexdigest()[:16]}",
    )  # fmt: skip
    await tx.run(
        "INSERT INTO platform.subscription (org_id, customer) VALUES (:org, :customer)",
        org=tx.org_id, customer=made["id"],
    )  # fmt: skip
    return await _row(tx)


def _yearly() -> Problem:
    return Problem(422, "invoice_yearly", "Paying by invoice is for a whole year")


async def buy(
    run: Runtime, org_id: UUID, *, name: str, email: str, plan: Paid, every: Every, how: How
) -> Page:
    if how == "invoice" and every != "year":
        raise _yearly()
    # It may be paid already, and the message about it late or lost
    await follow(run, org_id)
    people, _ = await head_count(run, org_id)
    standing = await standing_of(run, org_id)
    named = {"org_id": str(org_id)}
    line = {"price": _price_of(plan, every), "quantity": max(people, 1)}
    async with run.db.transaction(Module.PLATFORM, org_id=org_id) as tx:
        # Of a first order there is no row yet to wait for
        await tx.run("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))", k=f"plan:{org_id}")
        row = await _customer(tx, name, email)
        if row.status in LIVE:
            raise Problem(409, "already_bought", "There is a subscription already. Change it")
        if row.page:
            # Perhaps paid or expired a moment ago, and then there is nothing to close
            try:
                await stripe.call("POST", f"/checkout/sessions/{row.page}/expire")
            except Refused as e:
                log.info("payment page was closed", extra={"why": e.why})
        # What is left of the trial stays free. Stripe wants that to be two days or more
        left = standing.ends_at if standing.plan == "trial" and not standing.over else None
        if left and left < datetime.now(UTC) + timedelta(hours=49):
            left = None
        trial = {"trial_end": int(left.timestamp())} if left else {}
        if how == "invoice":
            started = await stripe.call(
                "POST", "/subscriptions",
                {
                    "customer": row.customer, "items": [line], "metadata": named, **trial,
                    "collection_method": "send_invoice", "days_until_due": _DAYS_TO_PAY,
                },
            )  # fmt: skip
            # Within the lock, so a second order sees it and starts no second subscription
            await tx.run(
                "UPDATE platform.subscription SET status = :status WHERE org_id = :org",
                status=stripe.read(started).status, org=org_id,
            )  # fmt: skip
            page, url = None, None
        else:
            made = await stripe.call(
                "POST", "/checkout/sessions",
                {
                    "mode": "subscription", "customer": row.customer, "line_items": [line],
                    "client_reference_id": str(org_id), "metadata": named,
                    "subscription_data": {"metadata": named, **trial},
                    "customer_update": {"address": "auto", "name": "auto"},
                    "billing_address_collection": "required",
                    "tax_id_collection": {"enabled": True},
                    "success_url": _back(org_id, "paid"), "cancel_url": _back(org_id, "closed"),
                },
            )  # fmt: skip
            page, url = made["id"], made["url"]
        await tx.run(
            "UPDATE platform.subscription SET page = :page WHERE org_id = :org",
            page=page, org=org_id,
        )  # fmt: skip
    if how == "invoice":
        await follow(run, org_id)
    return Page(url=url)


async def _change(run: Runtime, org_id: UUID, form: dict[str, Any]) -> None:
    async with run.db.transaction(Module.PLATFORM, org_id=org_id) as tx:
        row = await _row(tx)
        if row is None or row.status not in LIVE:
            raise Problem(409, "nothing_bought", "There is no subscription to change")
        if "items" in form:
            form = form | {"items": [{"id": row.item, **form["items"][0]}]}
        await stripe.call("POST", f"/subscriptions/{row.reference}", form)
    await follow(run, org_id)


async def switch(run: Runtime, org_id: UUID, plan: Paid, every: Every) -> None:
    """At once, in both directions. What was paid already counts towards the new price."""
    async with run.db.transaction(Module.PLATFORM, org_id=org_id) as tx:
        now = await bought(tx)
    if now and now.by_invoice and every != "year":
        raise _yearly()
    people, _ = await head_count(run, org_id)
    await _change(
        run, org_id,
        {
            "items": [{"price": _price_of(plan, every), "quantity": people}],
            "proration_behavior": "create_prorations", "cancel_at_period_end": False,
        },
    )  # fmt: skip


async def cancel(run: Runtime, org_id: UUID, *, take_back: bool = False) -> None:
    """At the end of what is paid."""
    await _change(run, org_id, {"cancel_at_period_end": not take_back})


async def portal(run: Runtime, org_id: UUID) -> Page:
    """Stripe's page with the invoices, the card and the address."""
    async with run.db.transaction(Module.PLATFORM, org_id=org_id) as tx:
        row = await _row(tx)
    if row is None:
        raise Problem(409, "nothing_bought", "There is no subscription yet")
    made = await stripe.call(
        "POST", "/billing_portal/sessions",
        {"customer": row.customer, "return_url": _back(org_id, "closed")},
    )  # fmt: skip
    return Page(url=made["url"])
