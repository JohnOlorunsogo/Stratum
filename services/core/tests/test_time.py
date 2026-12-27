"""TIM-1 to TIM-4: logging time, the timer, timesheets and corrections."""

import asyncio
from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine

from core.kit.db import Database, Module
from core.kit.events import Relay
from core.time_budget.leaving import LeaversTime
from tests.test_work import new_task
from tests.world import Org, Person, World, audited

MON, TUE = "2026-04-06", "2026-04-07"
TODAY = datetime.now(UTC).date().isoformat()


async def log(org: Org, who: Person, want: int = 201, **more: Any) -> Any:
    body = {"project_id": org.project["id"], "worked_on": TUE, "seconds": 3600} | more
    r = await who.http.post(f"{org.path}/time-entries", json=body)
    assert r.status_code == want, r.text
    return r.json()


async def week(org: Org, who: Person, monday: str = MON) -> Any:
    r = await who.http.get(f"{org.path}/weeks/{monday}")
    assert r.status_code == 200, r.text
    return r.json()


async def submit(org: Org, who: Person, monday: str = MON) -> Any:
    r = await who.http.post(f"{org.path}/weeks/{monday}/submit")
    assert r.status_code == 200, r.text
    return r.json()


async def decide(
    org: Org, who: Person, sheet: Any, want: int = 200, *, back: str = "", version: int = 0
) -> Any:
    r = await who.http.post(
        f"{org.path}/timesheets/{sheet['id']}/{'return' if back else 'approve'}",
        json={"reason": back} if back else None,
        headers={"If-Match": f'"{version or sheet["version"]}"'},
    )
    assert r.status_code == want, r.text
    return r.json()


async def approved(org: Org, who: Person, **more: Any) -> Any:
    entry = await log(org, who, **more)
    [sheet] = [s for s in (await submit(org, who))["timesheets"] if s["state"] == "submitted"]
    await decide(org, org.owner, sheet)
    return entry


async def test_logging_on_a_project_or_a_task(world: World) -> None:
    org = await world.org("Log")
    ann = await world.join(org, project_role="contributor")
    task = await new_task(org, title="Draw")
    entry = await log(org, ann, task_id=task["id"], note="Sketches", billable=False)
    assert (entry["state"], entry["billable"], entry["seconds"]) == ("open", False, 3600)
    await log(org, ann)
    found = await week(org, ann)
    assert [(e["task"] and e["task"]["title"]) for e in found["entries"]] == [None, "Draw"]
    assert found["entries"][0]["project"]["code"] == "WEB"
    # A lead sees everyone's on a task, others only their own
    path = f"{org.path}/time-entries"
    for who, n in ((org.owner, 1), (org.viewer, 0), (ann, 1)):
        r = await who.http.get(path, params={"task_id": task["id"]})
        assert len(r.json()["items"]) == n
    assert (await ann.http.get(path, params={"project_id": org.project["id"]})).status_code == 403


async def test_what_cannot_be_logged(world: World) -> None:
    org = await world.org("Refuse")
    tomorrow = datetime.now(UTC).date() + timedelta(days=3)
    for wrong in (
        {"seconds": 0}, {"seconds": 86401}, {"seconds": -60}, {"worked_on": tomorrow.isoformat()},
        {"task_id": world.b.task["id"]}, {"task_id": str(UUID(int=1))},
    ):  # fmt: skip
        await log(org, org.owner, 422, **wrong)
    await log(org, org.owner, 404, project_id=world.b.project["id"])
    r = await org.owner.http.post(f"{org.path}/projects/{org.project['id']}/archive")
    assert r.status_code in (200, 204), r.text
    assert (await log(org, org.owner, 409))["code"] == "project_archived"


async def test_changing_and_the_week_after_submitting(world: World) -> None:
    org = await world.org("Change")
    ann = await world.join(org, project_role="contributor")
    entry = await log(org, ann)
    path = f"{org.path}/time-entries/{entry['id']}"

    async def change(version: int, **values: Any) -> Any:
        return await ann.http.patch(path, json=values, headers={"If-Match": f'"{version}"'})

    r = await change(1, seconds=1800)
    assert (r.status_code, r.json()["seconds"], r.json()["version"]) == (200, 1800, 2)
    r = await change(1, seconds=900)
    assert (r.status_code, r.json()["current"]["seconds"]) == (412, 1800)
    sent = await submit(org, ann)
    assert [s["state"] for s in sent["timesheets"]] == ["submitted"]
    r = await change(3, seconds=60)
    assert (r.status_code, r.json()["code"]) == (409, "time_locked")
    assert (await ann.http.delete(path)).status_code == 409
    r = await ann.http.post(f"{org.path}/weeks/{MON}/withdraw")
    assert (r.status_code, r.json()["timesheets"]) == (200, [])
    assert (await ann.http.delete(path)).status_code == 204
    assert (await week(org, ann))["entries"] == []


async def test_a_sheet_is_returned_then_approved(world: World) -> None:
    org = await world.org("Return")
    ann = await world.join(org, project_role="contributor")
    await log(org, ann)
    [sheet] = (await submit(org, ann))["timesheets"]
    assert sheet["may_decide"] is False
    waiting = (await org.owner.http.get(f"{org.path}/timesheets")).json()["items"]
    assert {s["id"]: s["may_decide"] for s in waiting}[sheet["id"]] is True
    assert (await ann.http.get(f"{org.path}/timesheets")).json()["items"] == []
    # More arrives while the lead looks at it: what they saw is not what they would approve
    await log(org, ann, seconds=7200)
    [newer] = (await submit(org, ann))["timesheets"]
    assert (newer["id"], newer["seconds"]) == (sheet["id"], 10800)
    await decide(org, org.owner, sheet, 412)
    back = await decide(org, org.owner, newer, back="Which client was this?")
    assert (back["state"], back["reason"]) == ("returned", "Which client was this?")
    found = await week(org, ann)
    assert {e["state"] for e in found["entries"]} == {"open"}
    [again] = (await submit(org, ann))["timesheets"]
    assert (again["id"], again["reason"]) == (sheet["id"], None)
    done = await decide(org, org.owner, again)
    assert (done["state"], done["seconds"]) == ("approved", 10800)
    actions = [a for a, _ in await audited(world, org)]
    assert actions.count("timesheet.approved") == 1
    assert "timesheet.returned" in actions
    # Late hours: a second sheet, and the first stays as it was
    await log(org, ann, seconds=60)
    late = (await submit(org, ann))["timesheets"]
    assert [(s["state"], s["seconds"]) for s in late] == [("approved", 10800), ("submitted", 60)]


async def test_nobody_approves_their_own(world: World) -> None:
    org = await world.org("Own")
    await log(org, org.owner)
    [sheet] = (await submit(org, org.owner))["timesheets"]
    # The only one who approves anything here, so there is nobody else to ask
    assert sheet["may_decide"] is True
    ben = await world.join(org, project_role="manager")
    r = await decide(org, org.owner, sheet, 403)
    assert r["code"] == "own_timesheet"
    await decide(org, ben, sheet)


async def test_approved_time_is_only_added_to(world: World, db: Database) -> None:
    org = await world.org("Correct")
    ann = await world.join(org, project_role="contributor")
    entry = await approved(org, ann, seconds=7200)
    path = f"{org.path}/time-entries/{entry['id']}/correct"

    async def correct(who: Person, **body: Any) -> Any:
        return await who.http.post(path, json={"billable": True, "note": "Typo"} | body)

    r = await correct(ann, seconds=7200)
    assert r.json()["code"] == "nothing_to_correct"
    r = await correct(ann, seconds=5400)
    assert r.status_code == 201, r.text
    [less] = r.json()["entries"]
    assert (less["seconds"], less["corrects_id"], less["state"], less["worked_on"]) == (
        -1800, entry["id"], "open", TUE,
    )  # fmt: skip
    # The next one starts from where the last one ended
    r = await correct(ann, seconds=5400, billable=False)
    assert [(e["seconds"], e["billable"]) for e in r.json()["entries"]] == [
        (-5400, True), (5400, False),
    ]  # fmt: skip
    r = await ann.http.post(
        f"{org.path}/time-entries/{less['id']}/correct",
        json={"seconds": 0, "billable": True, "note": "No"},
    )
    assert r.json()["code"] == "is_correction"
    # A lead's correction of someone else's time waits for approval at once
    r = await correct(org.owner, seconds=3600, billable=False)
    assert [(e["seconds"], e["state"]) for e in r.json()["entries"]] == [(-1800, "submitted")]
    assert sum(e["seconds"] for e in (await week(org, ann))["entries"]) == 3600
    # Not even a mistake in the code can change what is approved
    for sql in (
        "UPDATE time_budget.time_entry SET seconds = 60 WHERE id = :id",
        "DELETE FROM time_budget.time_entry WHERE id = :id",
    ):
        with pytest.raises(IntegrityError, match="approved time is locked"):
            async with db.transaction(Module.TIME_BUDGET, org_id=org.id, user_id=ann.id) as tx:
                await tx.run(sql, id=UUID(entry["id"]))


async def timer(org: Org, who: Person, want: int = 201, **more: Any) -> Any:
    r = await who.http.post(
        f"{org.path}/timer", json={"project_id": org.project["id"], "today": TODAY} | more
    )
    assert r.status_code == want, r.text
    return r.json()


async def began(db: Database, org: Org, who: Person, hours: float) -> None:
    async with db.transaction(Module.TIME_BUDGET, org_id=org.id, user_id=who.id) as tx:
        await tx.run(
            "UPDATE time_budget.running_timer SET started_at = now() - make_interval(mins => :m)"
            " WHERE user_id = :who",
            m=int(hours * 60), who=who.id,
        )  # fmt: skip


async def test_one_timer_runs_over_all_organizations(world: World, db: Database) -> None:
    one, two = await world.org("One"), await world.org("Two")
    ann = await world.join(one, project_role="contributor")
    await world.add(two, ann)
    r = await two.owner.http.post(
        f"{two.path}/projects/{two.project['id']}/members",
        json={"kind": "user", "id": str(ann.id), "role": "contributor"},
    )
    assert r.status_code == 201, r.text
    await timer(one, ann, note="Hidden here")
    await began(db, one, ann, 1.5)
    # From the other organization it is seen to run, and no more than that
    seen = (await ann.http.get(f"{two.path}/timer")).json()["timer"]
    assert (seen["org_id"], seen["project"]) == (str(one.id), None)
    assert not any(seen[f] for f in ("project_id", "task_id", "note", "billable"))
    await asyncio.gather(timer(two, ann), timer(two, ann))
    r = await ann.http.get(f"{one.path}/time-entries")
    assert [(e["seconds"], e["note"]) for e in r.json()["items"]] == [(5400, "Hidden here")]
    r = await ann.http.post(f"{one.path}/timer/stop", json={})
    assert (r.status_code, r.json()) == (200, {"seconds": 60, "entry": None})
    r = await ann.http.post(f"{two.path}/timer/stop", json={})
    assert r.json()["code"] == "no_timer"


async def test_a_forgotten_timer_asks_how_long(world: World, db: Database) -> None:
    org = await world.org("Long")
    ann = await world.join(org, project_role="contributor")
    await timer(org, ann)
    await began(db, org, ann, 10.5)
    stop = f"{org.path}/timer/stop"
    r = await ann.http.post(stop, json={})
    assert (r.status_code, r.json()["code"]) == (409, "timer_long")
    assert (await timer(org, ann, 409))["code"] == "timer_long"
    r = await ann.http.post(stop, json={"seconds": 12 * 3600})
    assert (r.status_code, r.json()["code"]) == (422, "longer_than_ran")
    r = await ann.http.post(stop, json={"seconds": 27000})
    assert (r.status_code, r.json()["seconds"]) == (200, 27000)


async def test_leaving_saves_and_submits(
    world: World, db: Database, relay_engine: AsyncEngine
) -> None:
    org = await world.org("Leave")
    ann = await world.join(org, project_role="contributor")
    await log(org, ann)
    await timer(org, ann)
    await began(db, org, ann, 30)
    r = await org.owner.http.request("DELETE", f"{org.path}/members/{ann.id}")
    assert r.status_code == 204, r.text
    while await Relay(relay_engine).run_once():
        pass
    reader = LeaversTime(relay_engine, db)
    while await reader.run_once():
        pass
    mine = [
        s
        for s in (await org.owner.http.get(f"{org.path}/timesheets")).json()["items"]
        if s["user_id"] == str(ann.id)
    ]
    today = date.fromisoformat(TODAY)
    this_week = (today - timedelta(days=today.weekday())).isoformat()
    # The timer had run for 30 hours. Nobody can say now, so the lead sees 10 at most
    assert {(s["week_on"], s["seconds"]) for s in mine} == {(MON, 3600), (this_week, 36000)}
    assert mine[0]["person"]
    # Returned, it would wait for someone who never comes back
    assert (await decide(org, org.owner, mine[0], 409, back="Why?"))["code"] == "person_left"
    await decide(org, org.owner, mine[0])


async def test_a_task_fits_the_project_after_a_change(world: World) -> None:
    org = await world.org("Fits")
    task = await new_task(org)
    r = await org.owner.http.post(f"{org.path}/projects", json={"name": "Else", "code": "ELSE"})
    other = r.json()["id"]
    entry = await log(org, org.owner, task_id=task["id"])
    path = f"{org.path}/time-entries/{entry['id']}"

    async def change(version: int, **values: Any) -> Any:
        r = await org.owner.http.patch(path, json=values, headers={"If-Match": f'"{version}"'})
        return r.status_code, r.json()

    code, body = await change(1, project_id=other, task_id=task["id"])
    assert (code, body["code"]) == (422, "unknown_task")
    code, body = await change(1, project_id=other)
    assert (code, body["task_id"]) == (200, None)


async def test_nothing_is_taken_out_of_an_archived_project(world: World) -> None:
    org = await world.org("Shut")
    entry = await log(org, org.owner)
    r = await org.owner.http.post(f"{org.path}/projects/{org.project['id']}/archive")
    assert r.status_code in (200, 204), r.text
    r = await org.owner.http.delete(f"{org.path}/time-entries/{entry['id']}")
    assert (r.status_code, r.json()["code"]) == (409, "project_archived")


async def test_a_day_is_full_before_an_approver_misses_any(world: World, db: Database) -> None:
    org = await world.org("Full")
    async with db.transaction(Module.TIME_BUDGET, org_id=org.id, user_id=org.owner.id) as tx:
        await tx.run(
            "INSERT INTO time_budget.time_entry"
            " (org_id, user_id, project_id, worked_on, seconds, billable, created_by)"
            " SELECT :org, :me, :p, CAST(:day AS date), 60, true, :me FROM generate_series(1, 199)",
            org=org.id, me=org.owner.id, p=UUID(org.project["id"]), day=TUE,
        )  # fmt: skip
    await log(org, org.owner)
    assert (await log(org, org.owner, 409))["code"] == "day_full"
