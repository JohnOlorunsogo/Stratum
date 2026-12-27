"""BUD-1 to BUD-4: rates, budgets, alerts, expenses and billing exports."""

import asyncio
import csv
import io
import random
from collections import defaultdict
from datetime import date, timedelta
from fractions import Fraction
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from core.kit.db import Database
from core.kit.events import Relay
from core.time_budget.budgets import BudgetWatch
from tests.test_time import MON, TUE, approved, decide, log, submit
from tests.world import Org, Person, World, audited


async def send(
    who: Person, method: str, path: str, want: int = 200, version: int | None = None, **call: Any
) -> Any:
    headers = {} if version is None else {"If-Match": f'"{version}"'}
    r = await who.http.request(method, path, headers=headers, **call)
    assert r.status_code == want, r.text
    return r.json() if r.content and "json" in r.headers["content-type"] else r.text


def hourly(amount: int, since: str = "2026-01-01", **whose: Any) -> dict[str, Any]:
    return {"amount_minor": amount, "valid_from": since, **whose}


async def card(org: Org, *rates: dict[str, Any], want: int = 201, **about: Any) -> Any:
    body = {"currency": "EUR", "rates": list(rates)} | about
    return await send(org.owner, "POST", f"{org.path}/rate-cards", want, json=body)


async def budget(org: Org, version: int = 0, want: int = 200, **terms: Any) -> Any:
    body = {"kind": "time_and_materials", "currency": "EUR"} | terms
    path = f"{org.path}/projects/{org.project['id']}/budget"
    return await send(org.owner, "PUT", path, want, version, json=body)


async def used(org: Org) -> Any:
    path = f"{org.path}/projects/{org.project['id']}/budget"
    return (await send(org.owner, "GET", path))["used"]


async def empty(world: World, name: str) -> tuple[Org, Person]:
    """Without the hours that `World` logs, and with a contributor."""
    org = await world.org(name)
    await send(org.owner, "POST", f"{org.path}/weeks/2026-03-02/withdraw")
    for e in (await send(org.owner, "GET", f"{org.path}/time-entries"))["items"]:
        await send(org.owner, "DELETE", f"{org.path}/time-entries/{e['id']}", 204)
    return org, await world.join(org, project_role="contributor")


async def test_the_most_exact_rate_wins(world: World) -> None:
    org, ann = await empty(world, "Exact")
    await log(org, ann)
    await budget(org)
    assert (await used(org))["unpriced_seconds"] == 3600

    async def hour() -> int:
        now = await used(org)
        assert now["unpriced_seconds"] == 0
        return int(now["time_minor"])

    await card(org, hourly(5000), hourly(6000, "2026-04-01"), hourly(7000, "2026-04-08"))
    assert await hour() == 6000
    role = await send(org.owner, "POST", f"{org.path}/job-roles", 201, json={"name": "Designer"})
    client = {"client_id": org.client["id"]}
    path = f"{org.path}/projects/{org.project['id']}"
    now = await send(org.owner, "GET", path)
    await send(org.owner, "PATCH", path, 200, now["version"], json=client)
    await card(org, hourly(8000, role_id=role["id"]), **client)
    # The client's card says nothing about someone without that job role
    assert await hour() == 6000
    held = {"roles": [{"role_id": role["id"], "valid_from": "2026-04-07"}]}
    await send(org.owner, "PUT", f"{org.path}/members/{ann.id}/job-roles", json=held)
    assert await hour() == 8000
    await card(org, hourly(9000, user_id=str(ann.id)), project_id=org.project["id"])
    assert await hour() == 9000
    seen = await send(org.owner, "GET", f"{path}/rates")
    assert [bool(c["project_id"]) for c in seen["cards"]] == [True, False, False]
    assert seen["cards"][0]["names"] == {str(ann.id): "contributor"}
    # Another currency is another matter
    await card(org, hourly(1), currency="USD")
    assert await hour() == 9000


async def test_a_new_rate_leaves_approved_time_alone(world: World) -> None:
    org, ann = await empty(world, "Keep")
    made = await card(org, hourly(6000))
    entry = await approved(org, ann)
    await log(org, ann)
    path = f"{org.path}/rate-cards/{made['id']}"
    await send(org.owner, "PUT", path, 200, 1, json={"rates": [hourly(9000)]})
    assert (await used(org))["time_minor"] == 6000 + 9000
    r = await send(org.owner, "PUT", path, 412, 1, json={"rates": []})
    assert r["current"]["version"] == 2
    # A correction has the rate of what it corrects
    await send(
        ann, "POST", f"{org.path}/time-entries/{entry['id']}/correct", 201,
        json={"seconds": 1800, "billable": True, "note": "Half"},
    )  # fmt: skip
    assert (await used(org))["time_minor"] == 3000 + 9000


async def test_what_cannot_be_saved(world: World) -> None:
    org, ann = await empty(world, "Wrong")
    a, b = world.a, world.b
    await card(org, hourly(1), hourly(2), want=422)
    await card(org, hourly(1, user_id=str(b.owner.id)), want=422)
    await card(org, hourly(1, role_id=str(b.owner.id)), want=422)
    await card(org, client_id=b.client["id"], want=422)
    await card(org, project_id=b.project["id"], want=404)
    await budget(org, amount_minor=1, seconds=3600, want=422)
    await card(org, hourly(100))
    await card(org, want=409)
    await approved(org, ann)
    assert (await budget(org, currency="USD", want=409))["code"] == "currency_in_use"
    first = await asyncio.gather(
        *(budget_status(org, {"kind": "fixed_price", "currency": "EUR"}) for _ in range(3))
    )
    assert sorted(first) == [200, 412, 412]
    assert a.id != b.id


async def budget_status(org: Org, body: Any) -> int:
    path = f"{org.path}/projects/{org.project['id']}/budget"
    r = await org.owner.http.put(path, json=body, headers={"If-Match": '"0"'})
    return r.status_code


async def test_levels_are_told_once(world: World, db: Database, relay_engine: AsyncEngine) -> None:
    org, ann = await empty(world, "Levels")
    reader = BudgetWatch(relay_engine, db)
    reader.runtime = world.run

    async def told() -> list[int]:
        for _ in range(2):
            while await Relay(relay_engine).run_once():
                pass
            while await reader.run_once():
                pass
        async with relay_engine.connect() as conn:
            rows = await conn.execute(
                text(
                    "SELECT envelope FROM events.event_log WHERE org_id = :o"
                    " AND envelope->>'type' = 'time.budget.threshold_reached' ORDER BY position"
                ),
                {"o": org.id},
            )
            return [r.envelope["data"]["percent"] for r in rows]

    await card(org, hourly(10000))
    await budget(org, amount_minor=100000, thresholds=[50, 80, 100])
    await log(org, ann, seconds=4 * 3600)
    assert await told() == []
    entry = await log(org, ann, seconds=4 * 3600)
    assert await told() == [80]
    await log(org, ann, seconds=60)
    assert await told() == [80]
    # Below it again, so passing it again is news
    await send(ann, "DELETE", f"{org.path}/time-entries/{entry['id']}", 204)
    assert await told() == [80]
    levels = await budget(org, 1, amount_minor=100000, thresholds=[50, 80, 100])
    assert [bool(x["reached_at"]) for x in levels["thresholds"]] == [False, False, False]
    await log(org, ann, seconds=6 * 3600)
    assert await told() == [80, 100]
    # By hours, everything counts, billable or not. The 50 was passed before, so only 40 is news
    await budget(org, 2, seconds=20 * 3600, thresholds=[40, 50])
    assert await told() == [80, 100, 40]


async def test_expenses_are_approved_then_billed(world: World) -> None:
    org, ann = await empty(world, "Spend")
    path = f"{org.path}/expenses"
    body = {
        "project_id": org.project["id"], "spent_on": TUE, "description": "Train",
        "amount_minor": 4250, "currency": "EUR",
    }  # fmt: skip
    assert (await send(ann, "POST", path, 409, json=body))["code"] == "no_currency"
    await budget(org, amount_minor=100000)
    wrong = body | {"currency": "GBP"}
    assert (await send(ann, "POST", path, 409, json=wrong))["code"] == "other_currency"
    made = await send(ann, "POST", path, 201, json=body)
    assert (await used(org))["expense_minor"] == 4250
    assert (await budget(org, 1, currency="GBP", want=409))["code"] == "currency_in_use"
    one = f"{path}/{made['id']}"
    await send(ann, "PATCH", one, 200, 1, json={"amount_minor": 4300})
    await send(ann, "POST", f"{one}/approve", 403, 2)
    await send(org.owner, "POST", f"{one}/approve", 200, 2)
    assert (await send(ann, "PATCH", one, 409, 3, json={"billable": False}))["code"] == (
        "expense_locked"
    )
    mine = await send(org.owner, "POST", path, 201, json=body)
    # Alone in approving, until someone else can
    await world.join(org, project_role="manager")
    r = await send(org.owner, "POST", f"{path}/{mine['id']}/approve", 403, 1)
    assert r["code"] == "own_expense"
    listed = {"params": {"project_id": org.project["id"]}}
    assert len((await send(org.owner, "GET", path, **listed))["items"]) == 2
    assert len((await send(ann, "GET", path, **listed))["items"]) == 1
    export = await bill(org)
    assert (await send(org.owner, "POST", f"{one}/reopen", 409, 3))["code"] == "already_billed"
    await send(org.owner, "POST", f"{org.path}/exports/billing/{export['id']}/cancel", 204)
    await send(org.owner, "POST", f"{one}/reopen", 200, 3)
    assert (await send(ann, "DELETE", one, 409))["code"] == "was_billed"


async def bill(org: Org, want: int = 201, through: str = "2026-04-30") -> Any:
    body = {"project_ids": [org.project["id"]], "through_on": through}
    return await send(org.owner, "POST", f"{org.path}/exports/billing", want, json=body)


async def rows(org: Org, export: Any, **params: Any) -> list[dict[str, str]]:
    path = f"{org.path}/exports/billing/{export['id']}/csv"
    raw = await send(org.owner, "GET", path, params=params)
    # A minus sign is made harmless for spreadsheets with a quote in front
    return [
        {k: v.removeprefix("'") for k, v in r.items()} for r in csv.DictReader(io.StringIO(raw))
    ]


async def test_nothing_is_billed_twice(world: World) -> None:
    org, ann = await empty(world, "Once")
    await approved(org, ann, seconds=5400)
    assert (await bill(org, 409))["code"] == "time_without_rate"
    made = await card(org, hourly(9999))
    [waiting] = (await send(org.owner, "GET", f"{org.path}/billing", params={"through_on": TUE}))[
        "items"
    ]
    assert (waiting["seconds"], waiting["time_minor"]) == (5400, 14999)
    both = await asyncio.gather(
        *(
            org.owner.http.post(
                f"{org.path}/exports/billing",
                json={"project_ids": [org.project["id"]], "through_on": TUE},
            )
            for _ in range(2)
        )
    )
    assert sorted(r.status_code for r in both) == [201, 409]
    [export] = (await send(org.owner, "GET", f"{org.path}/exports/billing"))["items"]
    assert export["totals"] == [{"currency": "EUR", "amount_minor": 14999, "seconds": 5400}]
    # 149.985 rounds up, and the hours are billed at the rate of then even if it changes
    await send(
        org.owner, "PUT", f"{org.path}/rate-cards/{made['id']}", 200, 1,
        json={"rates": [hourly(1)]},
    )  # fmt: skip
    assert [(r["Kind"], r["Hours"], r["Rate"], r["Amount"]) for r in await rows(org, export)] == [
        ("Time", "1.5000", "99.99", "149.99")
    ]
    await send(org.owner, "POST", f"{org.path}/exports/billing/{export['id']}/cancel", 204)
    await bill(org)
    actions = [a for a, _ in await audited(world, org)]
    assert actions.count("billing.exported") == 2
    assert "billing.cancelled" in actions


async def test_a_fixed_price_bills_no_hours(world: World) -> None:
    org, ann = await empty(world, "Fixed")
    await budget(org, kind="fixed_price", amount_minor=500000)
    await approved(org, ann)
    [row] = await rows(org, await bill(org))
    assert (row["Kind"], row["Rate"], row["Amount"]) == ("Time, fixed price", "", "0.00")
    other, bo = await empty(world, "Free")
    await budget(other, kind="non_billable", seconds=36000)
    await approved(other, bo)
    assert (await bill(other, 409))["code"] == "nothing_to_bill"


def nearest(value: Fraction) -> int:
    """Halves away from zero, written without looking at how the product does it."""
    whole, rest = divmod(abs(value), 1)
    size = int(whole) + (rest >= Fraction(1, 2))
    return size if value >= 0 else -size


@pytest.mark.parametrize("seed", range(3))
async def test_totals_match_an_independent_count(world: World, seed: int) -> None:
    """The gate: to the minor unit, for random hours, rates, roles and corrections."""
    r = random.Random(seed)
    org, ann = await empty(world, f"Count{seed}")
    bo = await world.join(org, project_role="contributor")
    people = {str(ann.id): ann, str(bo.id): bo}
    role = await send(org.owner, "POST", f"{org.path}/job-roles", 201, json={"name": "Maker"})
    since = {p: MON if r.random() < 0.5 else "2026-04-14" for p in people}
    for p in people:
        held = {"roles": [{"role_id": role["id"], "valid_from": since[p]}]}
        await send(org.owner, "PUT", f"{org.path}/members/{p}/job-roles", json=held)
    days = [(date(2026, 4, 6) + timedelta(days=i)).isoformat() for i in range(14)]
    wanted: dict[tuple[str | None, str | None, str], int] = {(None, None, "2026-01-01"): 7777}
    for _ in range(12):
        whose = r.choice([(None, None), (None, role["id"]), (r.choice(list(people)), None)])
        wanted[(*whose, r.choice(days))] = r.randint(1, 20000)
    made = await card(org, *(hourly(a, d, user_id=u, role_id=o) for (u, o, d), a in wanted.items()))
    assert made["currency"] == "EUR"

    def price(person: str, day: str) -> int:
        for who, what in ((person, None), (None, role["id"]), (None, None)):
            if what and since[person] > day:
                continue
            fits = [(d, a) for (u, o, d), a in wanted.items() if (u, o) == (who, what) and d <= day]
            if fits:
                return max(fits)[1]
        raise AssertionError

    logged = []
    for _ in range(40):
        p, day = r.choice(list(people)), r.choice(days)
        e = await log(
            org, people[p], worked_on=day, seconds=r.randint(60, 30000), billable=r.random() < 0.8
        )
        logged.append((p, day, e["seconds"], e["billable"], e["id"]))

    async def approve_all() -> None:
        for p in people.values():
            for monday in (MON, "2026-04-13"):
                sent = await p.http.post(f"{org.path}/weeks/{monday}/submit")
                for sheet in sent.json().get("timesheets", []):
                    if sheet["state"] == "submitted":
                        await decide(org, org.owner, sheet)

    await approve_all()
    expected: dict[int, list[int]] = defaultdict(lambda: [0, 0])

    def count(person: str, day: str, seconds: int) -> None:
        rate = price(person, day)
        expected[rate][0] += seconds
        expected[rate][1] += nearest(Fraction(rate * seconds, 3600))

    for p, day, seconds, billable, _ in logged:
        if billable:
            count(p, day, seconds)
    for p, day, seconds, billable, entry_id in r.sample(logged, 8):
        should = r.randint(0, 30000)
        if should == seconds:
            continue
        body = {"seconds": should, "billable": billable, "note": "Recount"}
        path = f"{org.path}/time-entries/{entry_id}/correct"
        await send(people[p], "POST", path, 201, json=body)
        if billable:
            count(p, day, should - seconds)
    await approve_all()
    export = await bill(org)
    got = await rows(org, export)
    assert {round(float(x["Rate"]) * 100): round(float(x["Amount"]) * 100) for x in got} == {
        rate: money for rate, (_, money) in expected.items()
    }
    every = await rows(org, export, detail=True)
    total = sum(money for _, money in expected.values())
    assert sum(round(float(x["Amount"]) * 100) for x in every) == total
    assert (await used(org))["time_minor"] == total
    [listed] = (await send(org.owner, "GET", f"{org.path}/exports/billing"))["items"]
    assert listed["totals"][0]["amount_minor"] == total
    assert listed["totals"][0]["seconds"] == sum(s for s, _ in expected.values())


async def test_an_export_is_for_who_looks_after_every_project_in_it(world: World) -> None:
    org, ann = await empty(world, "Shared")
    await card(org, hourly(100))
    await approved(org, ann)
    export = await bill(org)
    boss = await world.join(org, project_role="manager")
    assert len((await send(boss, "GET", f"{org.path}/exports/billing"))["items"]) == 1
    second = await send(
        org.owner, "POST", f"{org.path}/projects", 201, json={"name": "Quiet", "code": "QUIET"}
    )
    await log(org, org.owner, project_id=second["id"])
    [sheet] = (await submit(org, org.owner))["timesheets"]
    r = await org.owner.http.post(
        f"{org.path}/timesheets/{sheet['id']}/approve", headers={"If-Match": '"1"'}
    )
    assert r.json()["code"] == "own_timesheet"
    member = {"kind": "user", "id": str(boss.id), "role": "manager"}
    path = f"{org.path}/projects/{second['id']}/members"
    await send(org.owner, "POST", path, 201, json=member)
    await decide(org, boss, sheet)
    both = await send(
        org.owner, "POST", f"{org.path}/exports/billing", 201,
        json={"project_ids": [second["id"], org.project["id"]], "through_on": TUE},
    )  # fmt: skip
    await send(boss, "GET", f"{org.path}/exports/billing/{both['id']}/csv")
    await send(org.owner, "DELETE", f"{path}/{boss.id}", 204, 1)
    await send(boss, "GET", f"{org.path}/exports/billing/{both['id']}/csv", 404)
    seen = (await send(boss, "GET", f"{org.path}/exports/billing"))["items"]
    assert [e["id"] for e in seen] == [export["id"]]
