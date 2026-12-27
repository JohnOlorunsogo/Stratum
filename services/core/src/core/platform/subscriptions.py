"""Keeping what an organization has equal to what it pays for.

Stripe is right about payment, always. Whatever tells us that something changed, we ask Stripe how
it stands now, so messages may arrive late, twice or in any order.
"""

import time
from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass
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
_PRICES_LAST = 600.0
_LATER = timedelta(minutes=10)
# Far longer than the calls of one order may take together
_AN_ORDER = timedelta(minutes=3)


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
    s = settings()
    name = next((n for n, reference in s.stripe_prices.items() if reference == price), None)
    name = name or s.stripe_old_prices.get(price)
    if name is None:
        return None
    plan, _, every = name.partition("_")
    return plan, every  # type: ignore[return-value]


def _price_of(plan: Paid, every: Every) -> str:
    return settings().stripe_prices[f"{plan}_{every}"]


_known: tuple[float, list[Price]] = (0.0, [])


async def prices() -> list[Price]:
    """They change once in a while, so Stripe is not asked for each visit."""
    global _known
    at, found = _known
    if found and time.monotonic() - at < _PRICES_LAST:
        return found
    found = []
    for name, reference in settings().stripe_prices.items():
        plan, _, every = name.partition("_")
        p = await stripe.call("GET", f"/prices/{reference}")
        found.append(
            Price(plan=plan, every=every, amount=p["unit_amount"], currency=p["currency"].upper())  # type: ignore[arg-type]
        )
    _known = (time.monotonic(), found)
    return found


# --- what we know -------------------------------------------------------------


async def _row(run: Runtime, org_id: UUID) -> Any:
    async with run.db.transaction(Module.PLATFORM, org_id=org_id) as tx:
        return await tx.one("SELECT * FROM platform.subscription WHERE org_id = :org", org=org_id)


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


async def _of_customer(customer: str) -> list[Subscription]:
    answer = await stripe.call(
        "GET", "/subscriptions", {"customer": customer, "status": "all", "limit": 10}
    )
    return [stripe.read(s) for s in answer["data"]]


async def follow(run: Runtime, org_id: UUID) -> bool:
    """False when the organization never came to a payment page."""
    async with run.db.transaction(Module.PLATFORM, org_id=org_id) as tx:
        question = await tx.one(
            "UPDATE platform.subscription SET asked = asked + 1 WHERE org_id = :org"
            " RETURNING asked, customer",
            org=org_id,
        )
    if question is None:
        return False
    # Nothing is held open meanwhile: Stripe may take its time, and others need the database
    found = await _of_customer(question.customer)
    if sum(s.status in LIVE for s in found) > 1:
        log.error("two subscriptions are paid for", extra={"organization": str(org_id)})
    people, _ = await head_count(run, org_id)
    async with run.db.transaction(Module.PLATFORM, org_id=org_id) as tx:
        now = await _write_down(tx, question.asked, _which(found), people)
    if now:
        await set_plan(run, org_id, now.plan, now.ends_at, answer=question.asked,
                       failing=now.failing)  # fmt: skip
    return True


@dataclass(frozen=True)
class _Now:
    plan: Paid
    ends_at: datetime | None
    failing: bool


async def _write_down(tx: Tx, asked: int, now: Subscription | None, people: int) -> _Now | None:
    """What the organization has by it. None when that says nothing about its plan."""
    row = await tx.one(
        "UPDATE platform.subscription SET answered = :asked, looked_at = now(), try_after = NULL"
        " WHERE org_id = :org AND answered < :asked RETURNING *",
        asked=asked, org=tx.org_id,
    )  # fmt: skip
    if row is None or now is None or now.status == "incomplete":
        return None
    kind = _named(now.price)
    if kind is None:
        # Changed by hand at Stripe, to a price that nobody told us about. The rest still counts
        log.error("unknown price", extra={"organization": str(tx.org_id), "price": now.price})
        kind = (row.plan, row.every) if row.plan else None
    failing = now.status in ("past_due", "unpaid")
    since = (row.failing_since or datetime.now(UTC)) if failing else None
    plan, every = kind or (None, None)
    await tx.run(
        "UPDATE platform.subscription SET reference = :id, item = :item, status = :status,"
        "   plan = :plan, every = :every, by_invoice = :invoice, people = :people,"
        "   renews_at = :renews, ends_at = :ends, failing_since = :since, people_due = :due"
        " WHERE org_id = :org",
        id=now.id, item=now.item, status=now.status, plan=plan, every=every,
        invoice=now.by_invoice, people=now.people, renews=now.renews_at, ends=now.ends_at,
        since=since, due=now.status in LIVE and people != now.people, org=tx.org_id,
    )  # fmt: skip
    if plan is None:
        return None
    ends = now.ends_at
    if since:
        ends = min(since + GRACE, ends or since + GRACE)
    elif now.status not in LIVE:
        ends = ends or datetime.now(UTC)
    return _Now(plan, ends, failing)


async def follow_again(relay_engine: AsyncEngine, run: Runtime) -> int:
    """A message from Stripe can be lost. Everyone is looked at once a day."""

    async def look(org_id: UUID) -> None:
        await follow(run, org_id)

    return await _each(relay_engine, run, "looked_at < now() - interval '1 day'", look)


async def _each(
    relay_engine: AsyncEngine, run: Runtime, due: str, do: Callable[[UUID], Awaitable[None]]
) -> int:
    """One organization that cannot be done must not keep the others waiting."""
    if not settings().sells:
        return 0
    async with relay_engine.connect() as conn:
        rows = await conn.execute(
            text(f"SELECT org_id FROM platform.subscription WHERE {due}"  # noqa: S608
                 " AND (try_after IS NULL OR try_after < now()) ORDER BY looked_at LIMIT :n"),
            {"n": _AT_ONCE},
        )  # fmt: skip
        orgs: list[UUID] = [r.org_id for r in rows]
    for org_id in orgs:
        try:
            await do(org_id)
        except Exception as e:
            log.exception(
                "a subscription was left for later",
                extra={"organization": str(org_id), "error": type(e).__name__},
            )
            async with run.db.transaction(Module.PLATFORM, org_id=org_id) as tx:
                await tx.run(
                    "UPDATE platform.subscription SET try_after = now() + :later"
                    " WHERE org_id = :org",
                    later=_LATER, org=org_id,
                )  # fmt: skip
    return len(orgs)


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
    async def tell(org_id: UUID) -> None:
        async with run.db.transaction(Module.PLATFORM, org_id=org_id) as tx:
            # First, so that whoever comes from here on is counted next time
            row = await tx.one(
                "UPDATE platform.subscription SET people_due = false WHERE org_id = :org"
                " RETURNING status, people, item",
                org=org_id,
            )
        assert row is not None  # noqa: S101
        people, _ = await head_count(run, org_id)
        if row.status not in LIVE or row.people == people:
            return
        try:
            await stripe.call(
                "POST", f"/subscription_items/{row.item}",
                {"quantity": people, "proration_behavior": "create_prorations"},
            )  # fmt: skip
        except Problem:
            await _set(run, org_id, people_due=True)
            raise
        await _set(run, org_id, people=people)

    return await _each(relay_engine, run, "people_due", tell)


async def _set(run: Runtime, org_id: UUID, **values: Any) -> None:
    sets = ", ".join(f"{name} = :{name}" for name in values)
    async with run.db.transaction(Module.PLATFORM, org_id=org_id) as tx:
        await tx.run(
            f"UPDATE platform.subscription SET {sets} WHERE org_id = :org",  # noqa: S608
            org=org_id, **values,
        )  # fmt: skip


# --- buying -------------------------------------------------------------------


class Page(BaseModel):
    """Where to send the browser, or nothing when it is done already."""

    url: str | None


def _back(org_id: UUID, result: str) -> str:
    return f"{settings().web_url}/o/{org_id}/plan?{result}=1"


async def _customer(run: Runtime, org_id: UUID, name: str, email: str) -> str:
    row = await _row(run, org_id)
    if row is None:
        made = await stripe.call(
            "POST", "/customers",
            {"name": name, "email": email, "metadata": {"org_id": str(org_id)}},
            once=f"customer-{org_id}-{sha256(f'{name} {email}'.encode()).hexdigest()[:16]}",
        )  # fmt: skip
        async with run.db.transaction(Module.PLATFORM, org_id=org_id) as tx:
            await tx.run(
                "INSERT INTO platform.subscription (org_id, customer) VALUES (:org, :customer)"
                # Whichever rule says it first: two orders at once have the customer in common too
                " ON CONFLICT DO NOTHING",
                org=org_id, customer=made["id"],
            )  # fmt: skip
        row = await _row(run, org_id)
    customer: str = row.customer
    return customer


@asynccontextmanager
async def _one_order(run: Runtime, org_id: UUID) -> AsyncIterator[Any]:
    """While one is under way, another is refused. It lets go by itself if this process dies."""
    async with run.db.transaction(Module.PLATFORM, org_id=org_id) as tx:
        row = await tx.one(
            "UPDATE platform.subscription SET ordering_until = now() + :lasts WHERE org_id = :org"
            " AND (ordering_until IS NULL OR ordering_until < now()) RETURNING *",
            lasts=_AN_ORDER, org=org_id,
        )  # fmt: skip
    if row is None:
        raise Problem(409, "order_under_way", "Someone is ordering right now. Try again soon")
    try:
        yield row
    finally:
        await _set(run, org_id, ordering_until=None)


def _yearly() -> Problem:
    return Problem(422, "invoice_yearly", "Paying by invoice is for a whole year")


def _bought_already() -> Problem:
    return Problem(409, "already_bought", "There is a subscription already. Change it")


async def buy(
    run: Runtime, org_id: UUID, *, name: str, email: str, plan: Paid, every: Every, how: How
) -> Page:
    if how == "invoice" and every != "year":
        raise _yearly()
    customer = await _customer(run, org_id, name, email)
    async with _one_order(run, org_id) as before:
        if before.page:
            # Perhaps paid or expired a moment ago, and then there is nothing to close
            try:
                await stripe.call("POST", f"/checkout/sessions/{before.page}/expire")
            except Refused as e:
                log.info("payment page was closed", extra={"why": e.why})
        # Only now: until then it could be paid, and the message about it may be late or lost
        await follow(run, org_id)
        if (await _row(run, org_id)).status in LIVE:
            raise _bought_already()
        people, _ = await head_count(run, org_id)
        standing = await standing_of(run, org_id)
        # What is left of the trial stays free. Stripe wants that to be two days or more
        left = standing.ends_at if standing.plan == "trial" and not standing.over else None
        if left and left < datetime.now(UTC) + timedelta(hours=49):
            left = None
        trial = {"trial_end": int(left.timestamp())} if left else {}
        named = {"org_id": str(org_id)}
        line = {"price": _price_of(plan, every), "quantity": max(people, 1)}
        if how == "invoice":
            await _nothing_open(customer)
            await stripe.call(
                "POST", "/subscriptions",
                {
                    "customer": customer, "items": [line], "metadata": named, **trial,
                    "collection_method": "send_invoice", "days_until_due": _DAYS_TO_PAY,
                },
            )  # fmt: skip
            await _set(run, org_id, page=None)
            # Before the next order may begin, so that it sees this one
            await follow(run, org_id)
            return Page(url=None)
        made = await stripe.call(
            "POST", "/checkout/sessions",
            {
                "mode": "subscription", "customer": customer, "line_items": [line],
                "client_reference_id": str(org_id), "metadata": named,
                "subscription_data": {"metadata": named, **trial},
                "customer_update": {"address": "auto", "name": "auto"},
                "billing_address_collection": "required",
                "tax_id_collection": {"enabled": True},
                "success_url": _back(org_id, "paid"), "cancel_url": _back(org_id, "closed"),
            },
        )  # fmt: skip
        await _set(run, org_id, page=made["id"])
        return Page(url=made["url"])


async def _nothing_open(customer: str) -> None:
    """Otherwise a year could begin on an invoice again and again, and none ever be paid."""
    for status in ("open", "uncollectible"):
        found = await stripe.call(
            "GET", "/invoices", {"customer": customer, "status": status, "limit": 1}
        )
        if found["data"]:
            raise Problem(409, "invoice_unpaid", "Pay the invoice that is still open first")


async def _change(run: Runtime, org_id: UUID, form: dict[str, Any]) -> None:
    row = await _row(run, org_id)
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


async def cancel_if_bought(run: Runtime, org_id: UUID) -> None:
    async with run.db.transaction(Module.PLATFORM, org_id=org_id) as tx:
        now = await bought(tx)
    if now and now.ends_at is None:
        await cancel(run, org_id)


async def stop(run: Runtime, org_id: UUID) -> None:
    """At once, because the organization is about to be deleted."""
    if not await follow(run, org_id):
        return
    row = await _row(run, org_id)
    if row is None:
        return
    # All of them: if two were bought by accident, nobody would know of the other one later
    for one in await _of_customer(row.customer):
        if one.status in LIVE:
            await stripe.call("DELETE", f"/subscriptions/{one.id}")


async def portal(run: Runtime, org_id: UUID) -> Page:
    """Stripe's page with the invoices, the card and the address."""
    row = await _row(run, org_id)
    if row is None:
        raise Problem(409, "nothing_bought", "There is no subscription yet")
    made = await stripe.call(
        "POST", "/billing_portal/sessions",
        {"customer": row.customer, "return_url": _back(org_id, "closed")},
    )  # fmt: skip
    return Page(url=made["url"])
