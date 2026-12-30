"""The plan of an organization: what it has, what is used, and paying for it."""

from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Header, Request
from pydantic import BaseModel

from core.ai.public import is_open as ai_is_open
from core.file.public import stored
from core.identity.public import (
    InOrg,
    OrgContext,
    Recently,
    head_count,
    org_name,
)
from core.kit import audit
from core.kit.api import Body
from core.kit.config import settings
from core.kit.db import Module
from core.kit.errors import Problem
from core.kit.limits import Rule
from core.kit.logs import log
from core.kit.plans import TERMS, Feature, Plan
from core.kit.runtime import Run, Runtime
from core.platform import stripe, subscriptions
from core.platform.stripe import Every, Paid
from core.platform.subscriptions import Bought, How, Page, Price

router = APIRouter(tags=["plan"])
PLAN = "/v1/orgs/{org_id}/plan"
# Each makes several calls to Stripe
ASKING = Rule("payment", 20, 60)


class Use(BaseModel):
    used: int
    # Null: no limit
    most: int | None


class PlanView(BaseModel):
    plan: Plan
    features: list[Feature]
    # When it becomes read-only, and whether it is already
    ends_at: datetime | None
    over: bool
    people: Use
    guests: Use
    storage: Use
    # False where nothing is sold, such as on a computer of one's own
    sells: bool
    can_pay: bool
    # Only for those who can pay
    bought: Bought | None


class PlanOffer(BaseModel):
    plan: Paid
    features: list[Feature]
    people: int | None
    storage_a_person: int
    guests_a_person: int
    prices: list[Price]


class Order(Body):
    plan: Paid
    every: Every
    how: How = "card"


class Switch(Body):
    plan: Paid
    every: Every


async def _known(run: Runtime, org: OrgContext) -> frozenset[Feature]:
    """AI is not mentioned before operators open it to them."""
    every = TERMS["business"].features
    return every if await ai_is_open(run, org.org_id) else every - {"ai"}


def _pays(org: OrgContext) -> bool:
    return org.role == "owner" or "billing" in org.extras


async def _payer(org: OrgContext, run: Runtime) -> None:
    await run.authz.require_change(
        org.user_id, "can_manage_billing", f"organization:{org.org_id}", visible="can_list_people"
    )
    # The permission engine may lag a moment behind a lost permission. The database does not
    if not _pays(org):
        raise Problem(403, "not_allowed", "Only owners and those with the Billing permission can"
                      " do this")  # fmt: skip
    if not settings().sells:
        raise Problem(409, "nothing_sold", "Nothing is sold here, and nothing runs out")


@router.get(PLAN, operation_id="getOurPlan")
async def get_plan(org: InOrg, run: Run) -> PlanView:
    await run.authz.require_read(org.user_id, "can_list_people", f"organization:{org.org_id}")
    s = org.standing
    people, guests = await head_count(run, org.org_id)
    bought = None
    if _pays(org):
        async with run.db.transaction(Module.PLATFORM, org_id=org.org_id) as tx:
            bought = await subscriptions.bought(tx)
    return PlanView(
        plan=s.plan, features=[f for f in sorted(await _known(run, org)) if s.has(f)],
        ends_at=s.ends_at if settings().sells else None, over=s.over,
        people=Use(used=people, most=s.most("people", people)),
        guests=Use(used=guests, most=s.most("guests", people)),
        storage=Use(used=await stored(run, org.org_id), most=s.most("storage", people)),
        sells=settings().sells, can_pay=settings().sells and _pays(org), bought=bought,
    )  # fmt: skip


@router.get(PLAN + "/offers", operation_id="listOffers")
async def list_offers(org: InOrg, run: Run) -> list[PlanOffer]:
    """What can be bought, and for how much."""
    await _payer(org, run)
    found, known = await subscriptions.prices(), await _known(run, org)
    return [
        PlanOffer(
            plan=plan, features=sorted(TERMS[plan].features & known), people=TERMS[plan].people,
            storage_a_person=TERMS[plan].storage_a_person,
            guests_a_person=TERMS[plan].guests_a_person,
            prices=[p for p in found if p.plan == plan],
        )
        for plan in ("team", "business")
    ]  # fmt: skip


@router.post(PLAN + "/payment", status_code=201, operation_id="startPayment")
async def start_payment(body: Order, org: InOrg, me: Recently, run: Run) -> Page:
    """Opens a payment page at Stripe, or sends an invoice."""
    await _payer(org, run)
    await run.limits.hit(ASKING, str(org.org_id))
    page = await subscriptions.buy(
        run, org.org_id, name=await org_name(run, org.org_id), email=me.user.email,
        plan=body.plan, every=body.every, how=body.how,
    )  # fmt: skip
    what = "bought" if body.how == "invoice" else "began_to_pay"
    await _log(run, org, what, body.plan, body.every)
    return page


@router.post(PLAN + "/payment/check", status_code=204, operation_id="checkPayment")
async def check_payment(org: InOrg, run: Run) -> None:
    """After coming back from the payment page. Stripe tells us too, but perhaps later."""
    await _payer(org, run)
    await run.limits.hit(ASKING, str(org.org_id))
    await subscriptions.follow(run, org.org_id)


@router.put(PLAN, status_code=204, operation_id="changePlan")
async def change_plan(body: Switch, org: InOrg, _: Recently, run: Run) -> None:
    await _payer(org, run)
    await subscriptions.switch(run, org.org_id, body.plan, body.every)
    await _log(run, org, "changed", body.plan, body.every)


@router.post(PLAN + "/cancel", status_code=204, operation_id="cancelPlan")
async def cancel_plan(org: InOrg, _: Recently, run: Run) -> None:
    """At the end of the time that is paid. Everything can still be read and exported then."""
    await _payer(org, run)
    await subscriptions.cancel(run, org.org_id)
    await _log(run, org, "cancelled")


@router.post(PLAN + "/keep", status_code=204, operation_id="keepPlan")
async def keep_plan(org: InOrg, _: Recently, run: Run) -> None:
    """Takes back a cancellation while the subscription still runs."""
    await _payer(org, run)
    await subscriptions.cancel(run, org.org_id, take_back=True)
    await _log(run, org, "kept")


@router.post(PLAN + "/invoices", operation_id="openInvoices")
async def open_invoices(org: InOrg, _: Recently, run: Run) -> Page:
    """Stripe's page with the invoices, the card and the address on them."""
    await _payer(org, run)
    page = await subscriptions.portal(run, org.org_id)
    await _log(run, org, "opened_invoices")
    return page


async def _log(
    run: Runtime, org: OrgContext, what: str, plan: str | None = None, every: str | None = None
) -> None:
    async with run.db.transaction(Module.PLATFORM, org_id=org.org_id, user_id=org.user_id) as tx:
        await audit.record(
            tx, "plan.changed", target=org.org_id, kind="organization", what=what, plan=plan,
            every=every,
        )  # fmt: skip


@router.post("/v1/stripe", status_code=204, include_in_schema=False)
async def from_stripe(
    request: Request, run: Run, stripe_signature: str = Header(default="", max_length=2000)
) -> None:
    """Messages from Stripe. They only say where to look."""
    if not settings().sells or not stripe_signature:
        raise Problem(400, "not_signed", "This is not from the payment service")
    body = await request.body()
    if not stripe.signed(body, stripe_signature):
        raise Problem(400, "not_signed", "This is not from the payment service")
    message = await request.json()
    about = message.get("data", {}).get("object", {})
    named = (about.get("metadata") or {}).get("org_id")
    try:
        org_id = UUID(named)
    except TypeError, ValueError:
        return  # Of something else that is sold through the same account
    log.info("message from Stripe", extra={"kind": message.get("type")})
    await subscriptions.follow(run, org_id)
