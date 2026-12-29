"""The dashboards of owners and administrators: what they add up, and what each may see of it."""

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from core.kit.db import Module
from core.platform.dashboard import Shared
from tests.test_approvals import client, wanted
from tests.test_files import ask
from tests.test_money import approve_waiting, budget, card, empty, hourly, send
from tests.test_time import log, submit
from tests.test_work import change, new_task
from tests.world import Org, Person, World, audited

NOW = datetime.now(UTC).date()
MONDAY = NOW - timedelta(days=NOW.weekday())
LAST = MONDAY - timedelta(days=7)
Q = f"today={NOW}"
MONEY = ("currency", "used_minor", "amount_minor")


async def board(org: Org, who: Person, want: int = 200, more: str = "") -> Any:
    return await ask(org, who, f"/dashboard?{Q}{more}", want)


async def money(org: Org, who: Person, want: int = 200, more: str = "") -> Any:
    return await ask(org, who, f"/dashboard/money?{Q}{more}", want)


async def share(
    org: Org, version: int, who: Person | None = None, want: int = 200, **v: Any
) -> Any:
    path = f"{org.path}/dashboard/sharing"
    return await send(who or org.owner, "PATCH", path, want, version, json=v)


async def open_to_all(org: Org) -> None:
    path = f"{org.path}/projects/{org.project['id']}"
    r = await org.owner.http.get(path)
    r = await org.owner.http.patch(
        path,
        json={"visibility": "organization"},
        headers={"If-Match": f'"{r.json()["version"]}"'},
    )
    assert r.status_code == 200, r.text


async def team(world: World, org: Org, name: str, size: int) -> list[Person]:
    people = [await world.join(org, project_role="contributor") for _ in range(size)]
    body = {"name": name, "member_ids": [str(p.id) for p in people]}
    await send(org.owner, "POST", f"{org.path}/teams", 201, json=body)
    return people


async def test_who_may_open_it(world: World) -> None:
    org = await world.org("Doors")
    admin = await world.join(org, "administrator")
    for path in ("/dashboard", "/dashboard/money"):
        for who, want in ((org.owner, 200), (admin, 200), (org.member, 404), (org.viewer, 404)):
            await ask(org, who, f"{path}?{Q}", want)
    # Only owners choose. Administrators know that they do
    for who, want in ((org.owner, 200), (admin, 403), (org.member, 404)):
        await ask(org, who, "/dashboard/sharing", want)
        await share(org, 0, who, want, waiting=False)
    await ask(org, org.owner, "/dashboard?today=2020-01-01", 422)


async def test_nothing_that_is_not_shared_leaves_the_server(world: World) -> None:
    org = await world.org("Shares")
    admin = await world.join(org, "administrator")
    await open_to_all(org)
    await budget(org, amount_minor=10_000)
    usual = Shared()
    parts = [p for p in Shared.model_fields if p not in ("budgets", "to_bill")]
    seen = await board(org, admin)
    assert {p for p in parts if seen[p] is not None} == {p for p in parts if getattr(usual, p)}
    assert await money(org, admin) == {"budgets": None, "to_bill": None}

    version = 0
    for part in parts:
        on = await share(org, version, **dict.fromkeys(parts, False) | {part: True})
        version = on["version"]
        seen = await board(org, admin)
        assert [p for p in parts if seen[p] is not None] == [part]
    # Their own work stays with them
    assert seen["to_do"] is not None

    on = await share(org, version, projects=True, budgets="percent", to_bill=True)
    seen = await money(org, admin)
    assert [b["percent"] for b in seen["budgets"]] == [0]
    assert all(b[f] is None for b in seen["budgets"] for f in MONEY)
    assert seen["to_bill"] is not None
    on = await share(org, on["version"], budgets="amounts")
    assert (await money(org, admin))["budgets"][0]["amount_minor"] == 10_000
    # Budgets stand in the list of projects
    await share(org, on["version"], projects=False)
    assert (await money(org, admin))["budgets"] is None


async def test_an_owner_sees_what_administrators_would(world: World) -> None:
    org = await world.org("Preview")
    mine = await board(org, org.owner)
    assert mine["hours"] is not None
    assert mine["sign_in"] is None
    # Nobody else could see to it here
    assert {t["kind"] for t in mine["to_do"]} >= {"join_requests"}
    admin = await world.join(org, "administrator")
    assert (await board(org, org.owner))["to_do"] is None
    theirs = await board(org, org.owner, more="&as_administrator=true")
    assert theirs["hours"] is None
    assert theirs["sign_in"]["app"] == theirs["people"]
    assert (await money(org, org.owner, more="&as_administrator=true"))["budgets"] is None
    # An administrator gets no more by asking for less
    assert (await board(org, admin, more="&as_administrator=false"))["hours"] is None


async def test_a_change_of_what_is_shared(world: World) -> None:
    org = await world.org("Sharing")
    before = await ask(org, org.owner, "/dashboard/sharing")
    assert (before["version"], before["administrators"], before["budgets"]) == (0, 0, "off")
    after = await share(org, 0, hours=True, budgets="percent")
    assert (after["version"], after["hours"], after["sign_in"]) == (1, True, True)
    # Someone who still had the old one open
    assert (await share(org, 0, want=412, hours=False))["current"]["hours"] is True
    # Nothing new, so nothing is written
    assert (await share(org, 1, hours=True))["version"] == 1
    assert (await share(org, 1, hours=False))["version"] == 2
    told = [e["data"]["detail"] for action, e in await audited(world, org)
            if action == "dashboard.changed"]  # fmt: skip
    assert told == [{"hours": "true", "budgets": "percent"}, {"hours": "false"}]


async def test_private_projects_are_only_counted(world: World) -> None:
    org = await world.org("Closed")
    admin = await world.join(org, "administrator")
    await new_task(org, title="Hidden step", milestone=True, due_on=str(NOW))
    await budget(org, amount_minor=10_000)
    on = await share(org, 0, waiting=True, hours=True, budgets="amounts", to_bill=True)
    seen, theirs = await board(org, admin), await money(org, admin)
    assert (seen["left_out"], seen["projects"], seen["milestones"]) == (1, [], [])
    assert sum(w["added"] for w in seen["weeks"]) == 0
    assert (theirs["budgets"], theirs["to_bill"]) == ([], [])
    assert "Website" not in str(seen)
    assert (await board(org, org.owner))["left_out"] == 0
    await open_to_all(org)
    seen = await board(org, admin)
    assert (seen["left_out"], [p["name"] for p in seen["projects"]]) == (0, ["Website"])
    assert [m["title"] for m in seen["milestones"]] == ["Hidden step"]
    assert on["version"] == 1


async def test_projects_weeks_and_clients(world: World, settle: Any) -> None:
    org = await world.org("Figures")
    view = await ask(org, org.owner, f"/projects/{org.project['id']}")
    done = next(s["id"] for s in view["statuses"] if s["category"] == "done")
    r = await org.owner.http.patch(
        f"{org.path}/projects/{org.project['id']}",
        json={"client_id": org.client["id"], "start_on": str(NOW - timedelta(days=5)),
              "due_on": str(NOW + timedelta(days=4))},
        headers={"If-Match": f'"{view["version"]}"'},
    )  # fmt: skip
    assert r.status_code == 200, r.text
    await client(world, org, "Kim")
    before = await board(org, org.owner)
    whole = await new_task(org, title="Whole")
    part = await new_task(org, title="Part", parent_id=whole["id"])
    await change(org, org.owner, part, 1, status_id=done)
    await new_task(org, title="Late", due_on=str(NOW - timedelta(days=1)))
    logo = await new_task(org, title="Send the logo")
    await change(org, org.owner, logo, 1, client_visible=True, waits_for_client=True)
    launch = await new_task(org, title="Launch", milestone=True, due_on=str(MONDAY))
    r = await change(org, org.owner, launch, 1, needs_approval=True)
    assert r.status_code == 200, r.text
    await new_task(org, title="Far", milestone=True, due_on=str(MONDAY + timedelta(days=35)))
    await wanted(org, task_id=launch["id"])
    await settle()

    now = await board(org, org.owner)
    [was], [p] = before["projects"], now["projects"]
    # The whole counts through its part
    assert p["tasks"] - was["tasks"] == 5
    assert p["tasks_done"] - was["tasks_done"] == 1
    assert (p["gone"], p["client"], p["waiting"]) == (50, "Client", 2)
    summary = await ask(org, org.owner, f"/projects/{p['id']}/summary?today={NOW}")
    assert all(p[f] == summary[f] for f in ("tasks", "tasks_done", "late", "waiting"))
    weeks = now["weeks"]
    assert [w["week_on"] for w in weeks] == [str(MONDAY - timedelta(days=7 * n))
                                             for n in reversed(range(12))]  # fmt: skip
    assert weeks[-1]["finished"] == 1
    assert weeks[-1]["added"] == p["tasks"]
    assert [m["title"] for m in now["milestones"]] == ["Launch"]
    assert now["milestones"][0]["needs_approval"] is True
    assert [(w["client"], w["count"]) for w in now["waiting"]] == [("Client", 2)]


async def test_teams_are_never_small_enough_to_show_a_person(world: World) -> None:
    org, _ = await empty(world, "Crowd")
    build = await team(world, org, "Build", 3)
    pair = await team(world, org, "Pair", 2)
    await log(org, build[0], worked_on=str(LAST), seconds=7200)
    await log(org, build[1], worked_on=str(LAST), seconds=3600, billable=False)
    await log(org, pair[0], worked_on=str(LAST), seconds=1800)
    await share(org, 0, hours=True)
    seen = await board(org, org.owner, more="&as_administrator=true")
    hours, sheets = seen["hours"], seen["timesheets"]
    assert [t["team"] for t in hours["teams"]] == ["Build", None]
    assert [t["team"] for t in sheets] == ["Build", None]
    assert "Pair" not in str(hours) + str(sheets)
    found = hours["teams"][0]
    assert (found["people"], found["billable_seconds"], found["other_seconds"]) == (3, 7200, 3600)
    assert (hours["billable_seconds"], hours["other_seconds"]) == (9000, 3600)
    assert sheets[0] == {
        "team": "Build", "approved": 0, "submitted": 0, "not_sent": 2, "no_time": 1
    }  # fmt: skip
    # Sent, and then approved
    await submit(org, build[0], str(LAST))
    await submit(org, build[1], str(LAST))
    [first, *_] = (await ask(org, org.owner, "/timesheets"))["items"]
    r = await org.owner.http.post(
        f"{org.path}/timesheets/{first['id']}/approve",
        headers={"If-Match": f'"{first["version"]}"'},
    )
    assert r.status_code == 200, r.text
    seen = await board(org, org.owner, more="&as_administrator=true")
    assert (seen["timesheets"][0]["approved"], seen["timesheets"][0]["submitted"]) == (1, 1)


async def test_fewer_than_three_people_show_no_hours(world: World) -> None:
    owner = await world.person("alone")
    r = await owner.http.post("/v1/orgs", json={"name": "Alone"})
    assert r.status_code == 201, r.text
    seen = (await owner.http.get(f"/v1/orgs/{r.json()['id']}/dashboard?{Q}")).json()
    assert seen["hours"]["teams"] == []
    assert seen["projects"] == []


async def test_who_is_here_and_what_there_is_time_for(world: World) -> None:
    org, _ = await empty(world, "Present")
    build = await team(world, org, "Build", 3)
    async with world.run.db.transaction(Module.IDENTITY, org_id=org.id) as tx:
        # Here since long ago, except one who came last Thursday
        for p, since in zip(build, (60, 60, 0), strict=True):
            at = MONDAY - timedelta(days=since) if since else LAST + timedelta(days=3)
            await tx.run(
                "UPDATE identity.membership SET created_at = CAST(:at AS date)"
                " WHERE org_id = :org AND user_id = :who",
                at=at, org=org.id, who=p.id,
            )  # fmt: skip
    path = f"{org.path}/members/{build[0].id}/time-off"
    for first in (MONDAY, LAST):
        days = {"first_on": str(first), "last_on": str(first + timedelta(days=1))}
        await send(org.owner, "POST", path, 201, json=days)
    seen = await board(org, org.owner, more="&as_administrator=true")
    here = seen["presence"]
    assert [d["day"] for d in here["days"]] == [str(MONDAY + timedelta(days=n)) for n in range(5)]
    assert next(t for t in here["teams"] if t["team"] == "Build")["here"] == [2, 2, 3, 3, 3]
    found = (await board(org, org.owner))["hours"]["teams"][0]
    # Four weeks for two of them, two days less for one, and two days for the one who is new
    assert found["available_seconds"] == (18 + 20 + 2) * 8 * 3600


async def test_money_is_what_the_projects_themselves_say(world: World) -> None:
    org, _ = await empty(world, "Money")
    people = await team(world, org, "Build", 1)
    await card(org, hourly(12_000))
    await budget(org, amount_minor=100_000)
    await log(org, people[0], worked_on=str(LAST), seconds=3 * 3600)
    now = await money(org, org.owner)
    assert now["to_bill"] == []
    assert now["budgets"] == [
        {"project_id": org.project["id"], "percent": 36, "currency": "EUR", "used_minor": 36_000,
         "amount_minor": 100_000}
    ]  # fmt: skip
    await submit(org, people[0], str(LAST))
    await approve_waiting(org)
    assert [(b["currency"], b["amount_minor"]) for b in (await money(org, org.owner))["to_bill"]] \
        == [("EUR", 36_000)]  # fmt: skip
    # What nobody approved yet counts for the budget, and not for the bill
    await log(org, people[0], worked_on=str(LAST + timedelta(days=7)), seconds=3600)
    now = await money(org, org.owner)
    assert [b["amount_minor"] for b in now["to_bill"]] == [36_000]
    assert [b["used_minor"] for b in now["budgets"]] == [48_000]


async def test_a_budget_in_hours(world: World) -> None:
    org, who = await empty(world, "By hours")
    await budget(org, seconds=10 * 3600)
    await log(org, who, worked_on=str(LAST), seconds=4 * 3600)
    [found] = (await money(org, org.owner))["budgets"]
    assert (found["percent"], *(found[f] for f in MONEY)) == (40, None, None, None)


@pytest.mark.parametrize("gone", ["withdrawn_at", "accepted_at"])
async def test_what_there_is_to_see_to(world: World, gone: str) -> None:
    org = await world.org("Waiting")
    await world.join(org, "administrator")

    async def kinds() -> dict[str, int]:
        found = (await board(org, org.owner, more="&as_administrator=true"))["to_do"]
        return {t["kind"]: t["count"] for t in found}

    # Its invitation still has a week
    assert await kinds() == {"join_requests": 1}
    async with world.run.db.transaction(Module.IDENTITY, org_id=org.id) as tx:
        await tx.run(
            "UPDATE identity.invitation SET expires_at = now() + interval '1 day'"
            " WHERE org_id = :org", org=org.id,
        )  # fmt: skip
        await tx.run(
            "DELETE FROM identity.credential WHERE user_id = :who AND kind = 'totp'",
            who=org.member.id,
        )
    async with world.run.db.transaction(Module.WORK, org_id=org.id) as tx:
        await tx.run("DELETE FROM work.project_member WHERE org_id = :org", org=org.id)
    assert await kinds() == {"join_requests": 1, "invitations": 1, "weak": 1, "no_lead": 1}
    async with world.run.db.transaction(Module.IDENTITY, org_id=org.id) as tx:
        await tx.run(f"UPDATE identity.invitation SET {gone} = now() WHERE org_id = :org",
                     org=org.id)  # fmt: skip
    assert "invitations" not in await kinds()
