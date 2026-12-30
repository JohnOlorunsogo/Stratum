"""What a plan allows, what happens when it ends, and paying for one."""

import asyncio
import hashlib
import hmac
import json
import os
import socket
import subprocess
import time
from collections.abc import AsyncIterator, Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID, uuid7

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncEngine

from core.identity import buying, joining, operator_view, organizations
from core.identity.public import standing_of
from core.kit import plans
from core.kit.config import settings
from core.kit.db import Database, Module
from core.kit.events import Relay
from core.kit.plans import Plan
from core.platform import closing, subscriptions
from core.platform.subscriptions import PeopleChange
from tests.test_work import new_task
from tests.world import Org, World, audited, letters

NAMES = {f"{plan}_{every}" for plan in ("team", "business") for every in ("month", "year")}
SECRET = "whsec_test"


@pytest.fixture(scope="session")
def stand_in() -> Iterator[str]:
    """The same one that `make dev` runs, so our half of the conversation is real."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    script = Path(__file__).parents[3] / "scripts/stand-in-stripe.mjs"
    # It tells nobody of what happens, as if every message got lost
    with subprocess.Popen(
        ["node", script, str(port)],
        env={"PATH": os.environ["PATH"], "STRIPE_HOOK": "http://127.0.0.1:1/"},
        stdout=subprocess.PIPE,
    ) as node:
        assert node.stdout
        node.stdout.readline()
        yield f"http://127.0.0.1:{port}"
        node.terminate()


@pytest.fixture
def selling(monkeypatch: pytest.MonkeyPatch, stand_in: str) -> None:
    for name, value in {
        "stripe_key": "sk_test", "stripe_webhook_secret": SECRET, "stripe_url": stand_in,
        "stripe_prices": {n: f"price_{n}" for n in NAMES},
    }.items():  # fmt: skip
        monkeypatch.setattr(settings(), name, value)


@pytest.fixture
async def stripe(selling: None, stand_in: str) -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient(base_url=stand_in) as http:
        yield http


async def put(
    db: Database, org: Org, plan: Plan, ends: timedelta | None = None, **agreed: int
) -> None:
    async with db.transaction(Module.IDENTITY, org_id=org.id) as tx:
        await tx.run(
            "UPDATE identity.organization SET plan = :plan, ends_at = now() + CAST(:e AS interval),"
            " agreed = CAST(:agreed AS jsonb) WHERE id = :org",
            plan=plan, e=ends, agreed=json.dumps(agreed), org=org.id,
        )  # fmt: skip


async def plan_of(org: Org) -> dict[str, Any]:
    r = await org.owner.http.get(f"{org.path}/plan")
    assert r.status_code == 200, r.text
    found: dict[str, Any] = r.json()
    return found


async def ask(org: Org, method: str, path: str, status: int = 204, **body: Any) -> Any:
    r = await org.owner.http.request(method, f"{org.path}/plan{path}", json=body or None)
    assert r.status_code == status, r.text
    return r.json() if r.content else None


# --- limits -------------------------------------------------------------------


async def test_where_nothing_is_sold_nothing_ends(world: World, db: Database) -> None:
    org = await world.org("Own computer")
    await put(db, org, "team", timedelta(days=-3))
    await new_task(org)
    now = await plan_of(org)
    assert (now["sells"], now["over"], now["ends_at"]) == (False, False, None)
    assert now["people"]["most"] is None
    # AI is not mentioned before operators open it: test_ai.py
    assert set(now["features"]) == plans.TERMS["business"].features - {"ai"}


async def test_a_new_organization_tries_everything_for_30_days(world: World, selling: None) -> None:
    org = await world.org("Trying")
    now = await plan_of(org)
    left = datetime.fromisoformat(now["ends_at"]) - datetime.now(UTC)
    assert timedelta(days=29) < left < timedelta(days=30, minutes=1)
    assert (now["plan"], now["over"], now["bought"]) == ("trial", False, None)
    # AI is not mentioned before operators open it: test_ai.py
    assert set(now["features"]) == plans.TERMS["business"].features - {"ai"}


async def test_when_it_is_over_everything_can_be_read_and_left(
    world: World, db: Database, selling: None
) -> None:
    org = await world.org("Over")
    task = await new_task(org, title="Still here")
    await put(db, org, "trial", timedelta(seconds=-1))
    http = org.owner.http
    r = await http.post(f"{org.path}/tasks", json={"project_id": org.project["id"], "title": "No"})
    assert (r.status_code, r.json()["code"]) == (402, "plan_ended")
    r = await http.patch(f"{org.path}/tasks/{task['id']}", json={"title": "No"},
                         headers={"If-Match": f'"{task["version"]}"'})  # fmt: skip
    assert r.status_code == 402
    assert (await http.get(f"{org.path}/tasks/{task['id']}")).json()["title"] == "Still here"
    r = await http.post(f"{org.path}/projects/{org.project['id']}/export")
    assert r.status_code == 200, r.text
    r = await http.request("DELETE", f"{org.path}/members/{org.member.id}")
    assert r.status_code == 204, r.text
    me = (await http.get("/v1/me")).json()["organizations"][0]
    assert me["read_only"] is True
    # A plan again, and work goes on
    await put(db, org, "business")
    await new_task(org)


async def test_the_team_plan_has_no_budgets_but_keeps_what_was_there(
    world: World, db: Database, selling: None
) -> None:
    org = await world.org("Fewer")
    path = f"{org.path}/projects/{org.project['id']}/budget"
    body = {"kind": "fixed_price", "currency": "EUR", "amount_minor": 500}
    r = await org.owner.http.put(path, json=body, headers={"If-Match": '"0"'})
    assert r.status_code == 200, r.text
    await put(db, org, "team")
    r = await org.owner.http.put(path, json=body, headers={"If-Match": '"1"'})
    assert (r.status_code, r.json()["code"], r.json()["feature"]) == (402, "not_in_plan", "budgets")
    assert (await org.owner.http.get(path)).json()["amount_minor"] == 500


async def test_people_fit_or_are_refused(world: World, db: Database, selling: None) -> None:
    org = await world.org("Full")
    people = (await plan_of(org))["people"]["used"]
    # Every sample organization has invited someone already
    await put(db, org, "team", people=people + 2)
    emails = [f"late-{uuid7()}@example.test" for _ in range(2)]
    http = org.owner.http
    r = await http.post(f"{org.path}/invitations", json={"email": emails[0]})
    assert r.status_code == 201, r.text
    # The open invitation has the last place. Sending it again takes no other
    again = await http.post(f"{org.path}/invitations", json={"email": emails[0]})
    assert again.status_code == 201, again.text
    r = await http.post(f"{org.path}/invitations", json={"email": emails[1]})
    assert (r.status_code, r.json()["code"], r.json()["limit"]) == (402, "limit_reached", "people")
    # And who comes when it is full after all, waits outside
    await put(db, org, "team", people=people)
    late = await world.person()
    with pytest.raises(Exception, match="no room for more people"):
        async with db.transaction(Module.IDENTITY, org_id=org.id, user_id=org.owner.id) as tx:
            await organizations.add_member(tx, world.run.authz, late.id, "member", [], how="domain")
    assert (await plan_of(org))["people"] == {"used": people, "most": people}


async def test_files_fit_or_are_refused(world: World, db: Database, selling: None) -> None:
    org = await world.org("Heavy")
    before = (await plan_of(org))["storage"]["used"]
    await put(db, org, "team", storage=before + 100)
    where = {"project_id": org.project["id"], "name": "a.txt"}
    http = org.owner.http
    r = await http.post(f"{org.path}/uploads", json=where | {"size": 60})
    assert r.status_code == 201, r.text
    # What is on its way counts
    r = await http.post(f"{org.path}/uploads", json=where | {"size": 41})
    assert (r.status_code, r.json()["limit"], r.json()["most"]) == (402, "storage", before + 100)
    assert (await http.post(f"{org.path}/uploads", json=where | {"size": 40})).status_code == 201
    assert (await plan_of(org))["storage"] == {"used": before + 100, "most": before + 100}


async def test_a_limit_grows_with_the_people(world: World, db: Database, selling: None) -> None:
    org = await world.org("Grows")
    await put(db, org, "team")
    now = await plan_of(org)
    assert now["storage"]["most"] == now["people"]["used"] * 10 * 10**9
    assert now["guests"]["most"] == now["people"]["used"] * 10


# --- the end is announced -----------------------------------------------------


async def test_the_end_is_said_a_week_before_a_day_before_and_then(
    world: World, db: Database, relay_engine: AsyncEngine, selling: None
) -> None:
    org = await world.org("Ending")

    async def told(left: timedelta) -> list[str]:
        await put(db, org, "trial", left)
        before = len(await letters(world, org.owner.email))
        while await buying.tell_of_the_end(relay_engine, db):
            pass
        return [m.kind for m in (await letters(world, org.owner.email))[before:]]

    assert await told(timedelta(days=8)) == []
    assert await told(timedelta(days=6)) == ["trial_ending"]
    assert await told(timedelta(days=5)) == []
    assert await told(timedelta(hours=20)) == ["trial_ending"]
    assert await told(timedelta(seconds=-5)) == ["trial_over"]
    assert await told(timedelta(days=-2)) == []


# --- paying -------------------------------------------------------------------


async def pay(org: Org, stripe: httpx.AsyncClient, plan: str = "team", every: str = "month") -> str:
    """As in a browser, with every message from the payment service lost."""
    page = await ask(org, "POST", "/payment", 201, plan=plan, every=every)
    assert (await stripe.post(page["url"])).status_code == 303
    await ask(org, "POST", "/payment/check")
    url: str = page["url"]
    return url


async def test_buying_changing_and_cancelling(
    world: World, stripe: httpx.AsyncClient, relay_engine: AsyncEngine
) -> None:
    org = await world.org("Buyers")
    offers = await ask(org, "GET", "/offers", 200)
    assert [o["plan"] for o in offers] == ["team", "business"]
    assert {(p["every"], p["amount"], p["currency"]) for p in offers[0]["prices"]} == {
        ("month", 1500, "USD"), ("year", 14400, "USD"),
    }  # fmt: skip
    await pay(org, stripe)
    now = await plan_of(org)
    assert (now["plan"], now["ends_at"]) == ("team", None)
    bought = now["bought"]
    assert (bought["people"], bought["every"], bought["failing"]) == (
        now["people"]["used"], "month", False,
    )  # fmt: skip
    r = await org.owner.http.post(
        f"{org.path}/plan/payment", json={"plan": "business", "every": "year"}
    )
    assert (r.status_code, r.json()["code"]) == (409, "already_bought")

    await ask(org, "PUT", "", plan="business", every="year")
    now = await plan_of(org)
    assert (now["plan"], now["bought"]["every"]) == ("business", "year")
    await ask(org, "POST", "/cancel")
    now = await plan_of(org)
    assert now["ends_at"] == now["bought"]["ends_at"] == now["bought"]["renews_at"]
    assert not now["over"]
    await ask(org, "POST", "/keep")
    assert (await plan_of(org))["ends_at"] is None
    said = [e["data"]["detail"] for a, e in await audited(world, org) if a == "plan.changed"]
    assert [d["what"] for d in said if "what" in d] == [
        "began_to_pay",
        "changed",
        "cancelled",
        "kept",
    ]
    before = next(d for d in said if "plan_before" in d)
    assert (before["plan_before"], before["plan"]) == ("trial", "team")


async def test_two_pages_are_not_paid_twice(world: World, stripe: httpx.AsyncClient) -> None:
    org = await world.org("Twice")
    first = await ask(org, "POST", "/payment", 201, plan="team", every="month")
    second = await ask(org, "POST", "/payment", 201, plan="business", every="month")
    assert "expired" in (await stripe.post(first["url"])).text
    assert (await stripe.post(second["url"])).status_code == 303
    # Paid, and nobody told us. Another page is refused all the same
    r = await org.owner.http.post(
        f"{org.path}/plan/payment", json={"plan": "team", "every": "month"}
    )
    assert r.json()["code"] == "already_bought"
    assert (await plan_of(org))["plan"] == "business"


async def test_two_orders_at_once_start_one_subscription(
    world: World, stripe: httpx.AsyncClient
) -> None:
    org = await world.org("Hasty")
    order = {"plan": "team", "every": "year", "how": "invoice"}
    answers = await asyncio.gather(
        *(org.owner.http.post(f"{org.path}/plan/payment", json=order) for _ in range(4))
    )
    assert sorted(a.status_code for a in answers) == [201, 409, 409, 409]


async def test_an_invoice_is_for_a_year(world: World, stripe: httpx.AsyncClient) -> None:
    org = await world.org("Invoiced")
    r = await org.owner.http.post(
        f"{org.path}/plan/payment", json={"plan": "team", "every": "month", "how": "invoice"}
    )
    assert (r.status_code, r.json()["code"]) == (422, "invoice_yearly")
    page = await ask(org, "POST", "/payment", 201, plan="team", every="year", how="invoice")
    assert page == {"url": None}
    now = await plan_of(org)
    assert (now["plan"], now["bought"]["by_invoice"]) == ("team", True)
    r = await org.owner.http.put(f"{org.path}/plan", json={"plan": "team", "every": "month"})
    assert r.json()["code"] == "invoice_yearly"


async def test_a_failed_payment_gets_two_weeks(
    world: World, stripe: httpx.AsyncClient, db: Database
) -> None:
    org = await world.org("Failing")
    await pay(org, stripe)
    await stripe.post(f"/v1/test/{org.id}", data={"status": "past_due"})
    await subscriptions.follow(world.run, org.id)
    now = await plan_of(org)
    left = datetime.fromisoformat(now["ends_at"]) - datetime.now(UTC)
    assert timedelta(days=13, hours=23) < left < timedelta(days=14, minutes=1)
    assert (now["over"], now["bought"]["failing"]) == (False, True)
    # Asked again a day later, the two weeks have not begun anew
    await subscriptions.follow(world.run, org.id)
    assert (await plan_of(org))["ends_at"] == now["ends_at"]
    kinds = [m.kind for m in await letters(world, org.owner.email)]
    assert kinds.count("payment_failed") == 1
    await stripe.post(f"/v1/test/{org.id}", data={"status": "active"})
    await subscriptions.follow(world.run, org.id)
    assert (await plan_of(org))["ends_at"] is None


async def test_a_subscription_that_ended_makes_it_read_only_until_the_next(
    world: World, stripe: httpx.AsyncClient
) -> None:
    org = await world.org("Back again")
    await pay(org, stripe)
    await stripe.post(
        f"/v1/test/{org.id}", data={"status": "canceled", "ended_at": int(time.time()) - 5}
    )
    await subscriptions.follow(world.run, org.id)
    now = await plan_of(org)
    assert (now["over"], now["bought"]) == (True, None)
    await pay(org, stripe, "business", "year")
    now = await plan_of(org)
    assert (now["plan"], now["over"]) == ("business", False)


async def test_what_was_agreed_by_hand_is_not_undone(
    world: World, stripe: httpx.AsyncClient, db: Database
) -> None:
    org = await world.org("Large")
    await pay(org, stripe)
    await put(db, org, "enterprise")
    await subscriptions.follow(world.run, org.id)
    assert (await standing_of(world.run, org.id)).plan == "enterprise"


async def test_who_comes_is_paid_for(
    world: World, stripe: httpx.AsyncClient, relay_engine: AsyncEngine
) -> None:
    org = await world.org("Hiring")
    await pay(org, stripe)
    before = (await plan_of(org))["bought"]["people"]
    await world.join(org)

    async def catch_up() -> None:
        while await Relay(relay_engine).run_once():
            pass
        while await PeopleChange(relay_engine, world.run.db).run_once():
            pass
        while await subscriptions.count_people(relay_engine, world.run):
            pass

    await catch_up()
    assert (await plan_of(org))["bought"]["people"] == before + 1
    await subscriptions.follow(world.run, org.id)
    assert (await plan_of(org))["bought"]["people"] == before + 1


async def test_nothing_is_held_open_while_the_payment_service_thinks(
    world: World,
    stripe: httpx.AsyncClient,
    relay_engine: AsyncEngine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Otherwise a few slow answers would leave no way to the database for anyone."""
    org, held, real = await world.org("Slow answers"), [], subscriptions.stripe.call

    async def watched(*args: Any, **more: Any) -> Any:
        held.append(world.run.db.engine.pool.checkedout())  # type: ignore[attr-defined]
        return await real(*args, **more)

    monkeypatch.setattr(subscriptions.stripe, "call", watched)
    monkeypatch.setattr(subscriptions, "_known", (0.0, []))
    await ask(org, "GET", "/offers", 200)
    await pay(org, stripe)
    await ask(org, "PUT", "", plan="business", every="year")
    await ask(org, "POST", "/cancel")
    await ask(org, "POST", "/invoices", 200)
    await world.join(org)
    await subscriptions._set(world.run, org.id, people_due=True)
    while await subscriptions.count_people(relay_engine, world.run):
        pass
    assert len(held) > 12
    assert set(held) == {0}


async def test_an_older_answer_that_comes_last_changes_nothing(
    world: World, stripe: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    org, real = await world.org("Overtaken"), subscriptions.stripe.call
    await pay(org, stripe)
    go, asked = asyncio.Event(), asyncio.Event()

    async def slow(*args: Any, **more: Any) -> Any:
        answer = await real(*args, **more)
        if not asked.is_set():
            asked.set()
            await go.wait()
        return answer

    monkeypatch.setattr(subscriptions.stripe, "call", slow)
    first = asyncio.create_task(subscriptions.follow(world.run, org.id))
    await asked.wait()
    await ask(org, "PUT", "", plan="business", every="year")
    go.set()
    await first
    now = await plan_of(org)
    assert (now["plan"], now["bought"]["plan"]) == ("business", "business")


async def test_one_that_fails_does_not_keep_the_others_waiting(
    world: World,
    stripe: httpx.AsyncClient,
    relay_engine: AsyncEngine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    broken, good = await world.org("Broken"), await world.org("Good")
    for org, days in ((broken, 9), (good, 8)):
        await pay(org, stripe)
        async with world.run.db.transaction(Module.PLATFORM, org_id=org.id) as tx:
            await tx.run(
                "UPDATE platform.subscription SET looked_at = now() - CAST(:d AS interval),"
                " people_due = true, people = 1 WHERE org_id = :org",
                d=timedelta(days=days), org=org.id,
            )  # fmt: skip
    real, tried = subscriptions.follow, []

    async def follow(run: Any, org_id: UUID) -> bool:
        tried.append(org_id)
        if org_id == broken.id:
            raise KeyError("items")
        return await real(run, org_id)

    monkeypatch.setattr(subscriptions, "follow", follow)
    while await subscriptions.follow_again(relay_engine, world.run):
        pass
    assert good.id in tried
    assert tried.count(broken.id) == 1


async def test_a_price_that_is_sold_no_longer(
    world: World, stripe: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    org = await world.org("Old price")
    await pay(org, stripe)
    await stripe.post(f"/v1/test/{org.id}", data={"price": "price_old"})
    # Nobody said what it stands for. What they had stays, and they can still leave
    await subscriptions.follow(world.run, org.id)
    now = await plan_of(org)
    assert (now["plan"], now["bought"]["plan"], now["ends_at"]) == ("team", "team", None)
    monkeypatch.setattr(settings(), "stripe_old_prices", {"price_old": "business_month"})
    await subscriptions.follow(world.run, org.id)
    assert (await plan_of(org))["plan"] == "business"
    monkeypatch.setattr(settings(), "stripe_old_prices", {})
    ended = {"status": "canceled", "ended_at": int(time.time()) - 5}
    await stripe.post(f"/v1/test/{org.id}", data=ended)
    await subscriptions.follow(world.run, org.id)
    now = await plan_of(org)
    assert (now["over"], now["bought"]) == (True, None)


async def test_no_second_invoice_before_the_first_is_paid(
    world: World, stripe: httpx.AsyncClient
) -> None:
    org = await world.org("Never pays")
    order = {"plan": "team", "every": "year", "how": "invoice"}
    await ask(org, "POST", "/payment", 201, **order)
    ended = {"status": "canceled", "ended_at": int(time.time()) - 5}
    await stripe.post(f"/v1/test/{org.id}", data=ended)
    r = await org.owner.http.post(f"{org.path}/plan/payment", json=order)
    assert (r.status_code, r.json()["code"]) == (409, "invoice_unpaid")
    # By card they can, and after paying too
    await ask(org, "POST", "/payment", 201, plan="team", every="year")
    await stripe.post(f"/v1/test/{org.id}", data={"paid": "true"})
    await ask(org, "POST", "/payment", 201, **order)


async def test_a_new_trial_outlives_the_old_subscription(
    world: World, stripe: httpx.AsyncClient, db: Database
) -> None:
    org = await world.org("Second chance")
    await pay(org, stripe)
    ended = {"status": "canceled", "ended_at": int(time.time()) - 5}
    await stripe.post(f"/v1/test/{org.id}", data=ended)
    await subscriptions.follow(world.run, org.id)
    await put(db, org, "trial", timedelta(days=14))
    await subscriptions.follow(world.run, org.id)
    now = await plan_of(org)
    assert (now["plan"], now["over"]) == ("trial", False)
    await pay(org, stripe, "business", "year")
    assert (await plan_of(org))["plan"] == "business"


async def test_owners_can_stop_paying_for_a_suspended_organization(
    world: World, stripe: httpx.AsyncClient, db: Database
) -> None:
    org = await world.org("Suspended payer")
    await pay(org, stripe)
    payer = await world.join(org, "administrator")
    await operator_view.suspend(db, org.id, "Too many letters")
    assert (await plan_of(org))["bought"]
    await ask(org, "POST", "/invoices", 200)
    await ask(org, "POST", "/cancel")
    assert (await plan_of(org))["bought"]["ends_at"]
    for r in (
        await org.owner.http.post(f"{org.path}/plan/keep"),
        await org.owner.http.get(f"{org.path}/projects"),
        await payer.http.get(f"{org.path}/plan"),
    ):
        assert (r.status_code, r.json()["code"]) == (403, "suspended")


async def test_a_full_or_ended_organization_does_not_stop_an_account(
    world: World, db: Database, selling: None
) -> None:
    org = await world.org("Full house")
    domain = f"{uuid7()}.example"
    async with db.transaction(Module.IDENTITY, org_id=org.id) as tx:
        await tx.run(
            "INSERT INTO identity.domain (org_id, id, name, joining, verified_at)"
            " VALUES (:o, :i, :n, 'automatic', now())",
            o=org.id, i=uuid7(), n=domain,
        )  # fmt: skip
    people = (await plan_of(org))["people"]["used"]

    async def arrives() -> bool:
        them = await world.person(domain=domain)
        async with db.transaction(Module.IDENTITY, org_id=None, user_id=them.id) as tx:
            await joining.join_automatically(tx, world.run.authz)
        found = (await them.http.get("/v1/me")).json()["organizations"]
        return [o["id"] for o in found] == [str(org.id)]

    await put(db, org, "team", people=people)
    assert not await arrives()
    await put(db, org, "trial", timedelta(seconds=-1))
    assert not await arrives()
    await put(db, org, "team", people=people + 1)
    assert await arrives()


async def test_closing_ends_the_subscription(
    world: World, stripe: httpx.AsyncClient, relay_engine: AsyncEngine
) -> None:
    org = await world.org("Closing payer")
    await pay(org, stripe)
    name = (await org.owner.http.get("/v1/me")).json()["organizations"][0]["name"]
    r = await org.owner.http.post(f"{org.path}/closing", json={"name": name})
    assert r.status_code == 200, r.text
    # Nothing more is charged, and this can be seen
    assert (await plan_of(org))["bought"]["ends_at"]
    async with world.run.db.transaction(Module.PLATFORM, org_id=org.id) as tx:
        customer = await tx.value(
            "SELECT customer FROM platform.subscription WHERE org_id = :o", o=org.id
        )
    async with world.run.db.transaction(Module.IDENTITY, org_id=org.id) as tx:
        await tx.run("UPDATE identity.organization SET closes_at = now() WHERE id = :o", o=org.id)
    await closing.erase_closed(relay_engine, world.run)
    found = (await stripe.get("/v1/subscriptions", params={"customer": customer})).json()["data"]
    assert [x["status"] for x in found] == ["canceled"]
    # A late message about it finds nobody, and does no harm
    assert await subscriptions.follow(world.run, org.id) is False


# --- messages from the payment service ----------------------------------------


def message(org_id: UUID | None, secret: str = SECRET, ago: int = 0) -> dict[str, Any]:
    about = {"metadata": {"org_id": str(org_id)} if org_id else {}}
    body = json.dumps({"type": "customer.subscription.updated", "data": {"object": about}})
    at = int(time.time()) - ago
    good = hmac.new(secret.encode(), f"{at}.{body}".encode(), hashlib.sha256).hexdigest()
    return {"content": body, "headers": {"stripe-signature": f"t={at},v1={good}"}}


async def test_a_message_says_only_where_to_look(world: World, stripe: httpx.AsyncClient) -> None:
    org = await world.org("Messages")
    page = await ask(org, "POST", "/payment", 201, plan="team", every="month")
    await stripe.post(page["url"])
    async with world.browser() as nobody:
        for wrong in (
            message(org.id, "whsec_other"), message(org.id, ago=600),
            message(org.id) | {"headers": {}},
            message(org.id) | {"headers": {"stripe-signature": "t=x,v1=y"}}
        ):  # fmt: skip
            assert (await nobody.post("/v1/stripe", **wrong)).status_code == 400
        assert (await plan_of(org))["plan"] == "trial"
        # Not about anyone here
        for other in (None, uuid7()):
            assert (await nobody.post("/v1/stripe", **message(other))).status_code == 204
        assert (await nobody.post("/v1/stripe", **message(org.id))).status_code == 204
    assert (await plan_of(org))["plan"] == "team"


async def test_without_an_answer_nothing_changes(
    world: World, stripe: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    org = await world.org("Unreachable")
    await pay(org, stripe)
    monkeypatch.setattr(settings(), "stripe_url", "http://127.0.0.1:1")
    r = await org.owner.http.post(f"{org.path}/plan/cancel")
    assert (r.status_code, r.json()["code"]) == (502, "payment_unavailable")
    assert (await plan_of(org))["bought"]["ends_at"] is None


async def test_only_owners_and_billing_see_what_is_paid(
    world: World, stripe: httpx.AsyncClient
) -> None:
    org = await world.org("Private money")
    await pay(org, stripe)
    seen = (await org.member.http.get(f"{org.path}/plan")).json()
    assert (seen["plan"], seen["can_pay"], seen["bought"]) == ("team", False, None)


def test_every_name_a_plan_uses_exists(world: World) -> None:
    paths = world.app.openapi()["paths"].values()
    known = {call["operationId"] for path in paths for call in path.values()}
    assert plans.ALWAYS | set(plans.NEEDS) <= known
