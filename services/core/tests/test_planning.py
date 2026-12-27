"""Dependencies, moving the plan, baselines, calendars and time off, through the API."""

import io
import time
import zipfile
from datetime import date, timedelta
from typing import Any
from uuid import UUID

import httpx
import pytest

from core.kit.db import Module
from core.work import plan
from tests.world import Org, World

MONDAY = date(2026, 3, 9)


def day(n: int) -> str:
    return (MONDAY + timedelta(days=n)).isoformat()


class Desk:
    """An organization with a project of its own, as its lead sees it."""

    def __init__(self, world: World, org: Org) -> None:
        self.world, self.org, self.http = world, org, org.owner.http
        self.project = ""

    async def call(self, method: str, path: str, want: int = 200, **sent: Any) -> Any:
        r: httpx.Response = await self.http.request(method, f"{self.org.path}/{path}", **sent)
        assert r.status_code == want, r.text
        return r.json() if r.content else None

    async def start(self, code: str = "PLAN") -> None:
        made = await self.call("POST", "projects", 201, json={"name": f"Plan {code}", "code": code})
        self.project = made["id"]

    async def task(self, title: str, start: int | None, due: int | None, **more: Any) -> Any:
        dates = {"start_on": None if start is None else day(start),
                 "due_on": None if due is None else day(due)}  # fmt: skip
        body = {"project_id": self.project, "title": title, **dates, **more}
        return await self.call("POST", "tasks", 201, json=body)

    async def link(self, before: Any, after: Any, want: int = 200, **how: Any) -> Any:
        path = f"tasks/{after['id']}/dependencies/{before['id']}"
        return await self.call("PUT", path, want, json=how)

    async def plan(self) -> Any:
        return await self.call("GET", f"projects/{self.project}/plan")

    async def preview(self, *moves: Any, want: int = 200) -> Any:
        path = f"projects/{self.project}/schedule:preview"
        return await self.call("POST", path, want, json={"moves": moves})

    async def save(self, *moves: Any, token: str, want: int = 200) -> Any:
        body = {"moves": moves, "token": token}
        return await self.call("POST", f"projects/{self.project}/schedule", want, json=body)

    async def dates(self, task: Any) -> tuple[Any, Any]:
        t = await self.call("GET", f"tasks/{task['id']}")
        return t["start_on"], t["due_on"]

    async def change(self, task: Any, want: int = 200, **values: Any) -> Any:
        now = await self.call("GET", f"tasks/{task['id']}")
        head = {"If-Match": f'"{now["version"]}"'}
        return await self.call("PATCH", f"tasks/{task['id']}", want, json=values, headers=head)


def move(task: Any, start: int | None, due: int | None, **more: Any) -> Any:
    return {
        "task_id": task["id"], "version": task["version"],
        "start_on": None if start is None else day(start),
        "due_on": None if due is None else day(due), **more,
    }  # fmt: skip


@pytest.fixture
async def desk(world: World) -> Desk:
    d = Desk(world, await world.org("Planning"))
    await d.start()
    return d


async def test_a_move_shows_what_else_shifts_and_one_undo_takes_it_back(desk: Desk) -> None:
    first = await desk.task("First", 0, 1)
    second = await desk.task("Second", 2, 3)
    launch = await desk.task("Launch", None, 4, milestone=True)
    await desk.link(first, second)
    await desk.link(second, launch)
    seen = await desk.plan()
    assert seen["too_early"] == []
    assert seen["ends_on"] == day(4)
    # Launch has a day to spare on both
    assert seen["slack"] == {first["id"]: 1, second["id"]: 1, launch["id"]: 0}

    wish = move(first, 2, None, keep_days=True)
    shown = await desk.preview(wish)
    after = {s["task_id"]: (s["after"]["start_on"], s["after"]["due_on"]) for s in shown["shifts"]}
    assert after == {
        first["id"]: (day(2), day(3)),
        # Over the weekend, still two working days
        second["id"]: (day(4), day(7)),
        launch["id"]: (None, day(7)),
    }
    assert (shown["ends_on_before"], shown["ends_on"]) == (day(4), day(7))
    assert await desk.dates(second) == (day(2), day(3)), "a preview saves nothing"

    done = await desk.save(wish, token=shown["token"])
    assert done["tasks"] == 3
    assert await desk.dates(second) == (day(4), day(7))
    history = await desk.call("GET", f"tasks/{second['id']}/history")
    assert {c["field"] for c in history["items"][:2]} == {"start_on", "due_on"}

    # Somebody moved one of them since, so that one stays
    await desk.change(launch, due_on=day(9))
    back = await desk.call("POST", f"bulk-changes/{done['id']}/undo")
    assert (back["tasks"], [s["code"] for s in back["skipped"]]) == (2, ["changed"])
    assert await desk.dates(first) == (day(0), day(1))
    assert await desk.dates(second) == (day(2), day(3))
    assert await desk.dates(launch) == (None, day(9))


async def test_only_what_was_shown_is_saved(desk: Desk) -> None:
    first, second = await desk.task("First", 0, 0), await desk.task("Second", 1, 1)
    await desk.link(first, second)
    wish = move(first, 1, 1)
    shown = await desk.preview(wish)
    await desk.change(second, due_on=day(3), start_on=day(1))
    refused = await desk.save(wish, token=shown["token"], want=409)
    assert refused["code"] == "changed_since_preview"
    assert refused["current"]["shifts"][1]["after"] == {"start_on": day(2), "due_on": day(4)}
    assert await desk.dates(first) == (day(0), day(0))
    await desk.save(wish, token=refused["current"]["token"])
    stale = await desk.preview(wish, want=409)
    assert stale["code"] == "task_changed"


async def test_links_never_move_anything_on_their_own(desk: Desk) -> None:
    first, second = await desk.task("First", 0, 4), await desk.task("Second", 0, 0)
    await desk.link(first, second, lag_days=1)
    assert await desk.dates(second) == (day(0), day(0))
    seen = await desk.plan()
    assert [(s["task_id"], s["after"]["start_on"]) for s in seen["too_early"]] == [
        (second["id"], day(8))
    ]
    shown = await desk.preview()
    await desk.save(token=shown["token"])
    assert (await desk.plan())["too_early"] == []
    assert await desk.dates(second) == (day(8), day(8))


async def test_nothing_can_wait_for_itself(desk: Desk) -> None:
    a, b, c = [await desk.task(t, 0, 0) for t in "abc"]
    await desk.link(a, b)
    await desk.link(b, c)
    no = await desk.link(c, a, 422)
    assert no["code"] == "circular_dependency"
    assert sorted(no["tasks"]) == [a["number"], b["number"], c["number"]]
    assert (await desk.link(a, a, 422))["code"] == "circular_dependency"
    # Nor by going under what waits for it
    under = await desk.change(c, 422, parent_id=b["id"])
    assert under["code"] == "circular_dependency"
    # A task in the trash still counts, so that coming back closes no circle
    await desk.call("DELETE", f"tasks/{b['id']}", 204)
    assert (await desk.plan())["dependencies"] == []
    assert (await desk.link(c, a, 422))["code"] == "circular_dependency"
    await desk.call("POST", f"tasks/{b['id']}/restore")
    assert len((await desk.plan())["dependencies"]) == 2
    # Changing one replaces it
    await desk.link(a, b, kind="SS", lag_days=-2)
    links = (await desk.plan())["dependencies"]
    assert {(x["kind"], x["lag_days"]) for x in links} == {("SS", -2), ("FS", 0)}
    history = (await desk.call("GET", f"tasks/{b['id']}/history"))["items"]
    assert history[0]["field"] == "waits_for"
    assert (history[0]["before"]["kind"], history[0]["after"]["lag"]) == ("FS", -2)
    await desk.call("DELETE", f"tasks/{b['id']}/dependencies/{a['id']}", 204)
    await desk.link(c, a)


async def test_a_dependency_stays_inside_a_project(desk: Desk) -> None:
    here = await desk.task("Here", 0, 0)
    first = desk.project
    await desk.start("OTHER")
    there = await desk.task("There", 0, 0)
    assert (await desk.link(there, here, 422))["code"] == "unknown_task"
    assert first != desk.project


async def test_milestones(desk: Desk) -> None:
    point = await desk.task("Launch", None, 3, milestone=True)
    assert (point["milestone"], point["start_on"]) == (True, None)
    body = {"project_id": desk.project, "title": "x", "start_on": day(0), "milestone": True}
    no = await desk.call("POST", "tasks", 422, json=body)
    assert no["code"] == "milestone_has_start"
    under = body | {"start_on": None, "milestone": False, "parent_id": point["id"]}
    assert (await desk.call("POST", "tasks", 422, json=under))["code"] == "parent_is_milestone"
    # A task becomes one at its end
    task = await desk.task("Task", 1, 2)
    now = await desk.change(task, milestone=True)
    assert (now["start_on"], now["due_on"]) == (None, day(2))
    assert (await desk.change(task, 422, start_on=day(0)))["code"] == "milestone_has_start"
    parent = await desk.task("Parent", 0, 4)
    await desk.task("Child", 0, 1, parent_id=parent["id"])
    no = await desk.change(parent, 422, milestone=True)
    assert no["code"] == "milestone_with_subtasks"


async def test_starting_a_project_saves_its_baseline_once(desk: Desk) -> None:
    task = await desk.task("Task", 0, 1, estimate_secs=3600)
    project = await desk.call("GET", f"projects/{desk.project}")
    assert project["status"] == "planned"
    assert (await desk.plan())["baseline"] is None

    async def status(to: str) -> None:
        now = await desk.call("GET", f"projects/{desk.project}")
        head = {"If-Match": f'"{now["version"]}"'}
        await desk.call("PATCH", f"projects/{desk.project}", json={"status": to}, headers=head)

    await status("active")
    first = (await desk.plan())["baseline"]
    item = {"task_id": task["id"], "start_on": day(0), "due_on": day(1), "estimate_secs": 3600}
    assert first["items"] == [item]
    await desk.change(task, due_on=day(2))
    await status("on_hold")
    await status("active")
    assert (await desk.plan())["baseline"] == first, "the first one stays"
    no = await desk.call("POST", f"projects/{desk.project}/baselines", 409)
    assert no["code"] == "has_baseline"


async def test_holidays_and_time_off_shape_the_plan(desk: Desk, world: World) -> None:
    holidays = [{"day": day(2), "name": "Founders"}, {"day": day(2), "name": "Rain"}]
    made = await desk.call(
        "POST", "calendars", 201,
        json={"name": "Northern", "weekdays": [4, 0, 1, 2, 3, 3], "is_default": True,
              "holidays": holidays},
    )  # fmt: skip
    assert made["holidays"] == [{"day": day(2), "name": "Founders, Rain"}]
    assert made["weekdays"] == [0, 1, 2, 3, 4]
    me = desk.org.owner.id
    off = await desk.call(
        "POST", f"members/{me}/time-off", 201, json={"first_on": day(3), "last_on": day(3)}
    )
    task = await desk.task("Two days", 0, 1, owner_id=str(me))
    seen = await desk.plan()
    assert seen["work_days"] == {task["id"]: 2}
    assert seen["working"]["holidays"] == made["holidays"]
    # Tuesday, then neither the holiday nor the day off, so Friday
    shown = await desk.preview(move(task, 1, None, keep_days=True))
    assert shown["shifts"][0]["after"] == {"start_on": day(1), "due_on": day(4)}

    # A project can have another one. Without it, the default applies again
    other = await desk.call(
        "POST", "calendars", 201, json={"name": "Southern", "weekdays": [6, 0, 1, 2, 3]}
    )
    now = await desk.call("GET", f"projects/{desk.project}")
    head = {"If-Match": f'"{now["version"]}"'}
    path = f"projects/{desk.project}"
    await desk.call("PATCH", path, json={"calendar_id": other["id"]}, headers=head)
    assert (await desk.plan())["working"] == {"weekdays": [0, 1, 2, 3, 6], "holidays": []}
    await desk.call("DELETE", f"calendars/{other['id']}", 204)
    assert (await desk.plan())["working"]["holidays"] == made["holidays"]
    head = {"If-Match": f'"{now["version"] + 1}"'}
    no = await desk.call("PATCH", path, 422, json={"calendar_id": other["id"]}, headers=head)
    assert no["code"] == "unknown_calendar"

    # Only one default, and a stale change is refused
    third = await desk.call(
        "POST", "calendars", 201, json={"name": "Third", "weekdays": [0], "is_default": True}
    )
    every = {c["name"]: c for c in await desk.call("GET", "calendars")}
    assert [n for n, c in every.items() if c["is_default"]] == ["Third"]
    values = {"name": "northern", "weekdays": [0]}
    path = f"calendars/{third['id']}"
    taken = await desk.call("PUT", path, 409, json=values, headers={"If-Match": '"1"'})
    assert taken["code"] == "name_taken"
    path = f"calendars/{made['id']}"
    await desk.call("PUT", path, 412, json=values, headers={"If-Match": '"1"'})

    person = await world.join(desk.org)
    r = await person.http.get(f"{desk.org.path}/members/{me}/time-off")
    assert r.status_code == 404, "others do not see when someone is away"
    r = await person.http.delete(f"{desk.org.path}/time-off/{off['id']}")
    assert r.status_code == 404
    mine = f"{desk.org.path}/members/{person.id}/time-off"
    body = {"first_on": day(0), "last_on": day(1)}
    assert (await person.http.post(mine, json=body)).status_code == 201
    assert len((await person.http.get(mine)).json()) == 1
    assert (await person.http.post(mine, json={"first_on": day(1), "last_on": day(0)})).is_error


async def test_public_holidays(desk: Desk) -> None:
    countries = await desk.call("GET", "holiday-countries")
    assert "BY" in next(c for c in countries if c["code"] == "DE")["regions"]
    found = await desk.call(
        "GET", "public-holidays", params={"country": "DE", "region": "BY", "year": 2027, "years": 2}
    )
    assert {"2027-12-25", "2028-12-25", "2027-01-06"} <= {h["day"] for h in found}
    no = await desk.call("GET", "public-holidays", 422, params={"country": "XX", "year": 2027})
    assert no["code"] == "unknown_country"


def picked(*tasks: Any) -> list[Any]:
    return [{"id": t["id"], "version": t["version"]} for t in tasks]


async def test_dependencies_go_along_with_tasks_that_move_together(desk: Desk) -> None:
    a, b, c = [await desk.task(t, 0, 0) for t in "abc"]
    await desk.link(a, b, kind="FF", lag_days=3)
    await desk.link(b, c)
    here = desk.project
    await desk.start("THERE")
    there = desk.project
    desk.project = here
    body = {"task_ids": [a["id"], b["id"]], "to_project_id": there}
    fit = await desk.call("POST", f"projects/{here}/bulk-fit", json=body)
    assert fit["dependencies"] == 1
    move_ = {"tasks": picked(a, b), "to_project_id": there}
    copied = await desk.call("POST", f"projects/{here}/bulk-copy", json=move_)
    assert copied["tasks"] == 2
    assert len((await desk.plan())["dependencies"]) == 2
    done = await desk.call("POST", f"projects/{here}/bulk-move", json=move_)
    assert (await desk.plan())["dependencies"] == []
    said = (await desk.call("GET", f"tasks/{c['id']}/history"))["items"][0]
    assert (said["field"], said["before"]["title"], said["after"]) == ("waits_for", "b", None)
    desk.project = there
    links = (await desk.plan())["dependencies"]
    assert {(x["kind"], x["lag_days"]) for x in links} == {("FF", 3)}
    assert len(links) == 2
    desk.project = here
    await desk.call("POST", f"bulk-changes/{done['id']}/undo")
    links = (await desk.plan())["dependencies"]
    assert {(x["before_id"], x["after_id"], x["kind"]) for x in links} == {
        (a["id"], b["id"], "FF"), (b["id"], c["id"], "FS"),
    }  # fmt: skip


async def test_an_undone_move_closes_no_circle(desk: Desk) -> None:
    a, b, c = [await desk.task(t, 0, 0) for t in "abc"]
    await desk.link(a, b)
    await desk.link(b, c)
    here = desk.project
    await desk.start("THERE")
    body = {"tasks": picked(b), "to_project_id": desk.project}
    done = await desk.call("POST", f"projects/{here}/bulk-move", json=body)
    desk.project = here
    await desk.link(c, a)
    back = await desk.call("POST", f"bulk-changes/{done['id']}/undo")
    assert (back["tasks"], [s["code"] for s in back["skipped"]]) == (1, ["partly"])
    assert len((await desk.plan())["dependencies"]) == 1


async def test_the_export_names_what_a_task_waits_for(desk: Desk) -> None:
    a, b = await desk.task("a", 0, 0), await desk.task("b", 1, 1)
    await desk.link(a, b, lag_days=-1)
    r = await desk.http.post(f"{desk.org.path}/projects/{desk.project}/export")
    lines = zipfile.ZipFile(io.BytesIO(r.content)).read("tasks.csv").decode().splitlines()
    assert lines[2].endswith(f'PLAN-{a["number"]} FS-1"')


async def test_a_large_plan_is_worked_out_quickly(desk: Desk) -> None:
    """Of 2,000 tasks in a chain, each waiting for the one before it."""
    async with desk.world.run.db.transaction(
        Module.WORK, org_id=desk.org.id, user_id=desk.org.owner.id
    ) as tx:
        ids = {"org": desk.org.id, "p": UUID(desk.project), "by": desk.org.owner.id}
        await tx.run(
            "INSERT INTO work.task (org_id, project_id, number, title, status_id, priority, rank,"
            " created_by, start_on, due_on, work_days)"
            " SELECT :org, :p, 100000 + n, 'T' || n, (SELECT id FROM work.workflow_status"
            "   WHERE project_id = :p AND category = 'ready' LIMIT 1), 2,"
            "   'n' || lpad(n::text, 6, '0'), :by, CAST(:day AS date), CAST(:day AS date), 1"
            " FROM generate_series(1, 2000) n",
            **ids, day=MONDAY,
        )  # fmt: skip
        await tx.run(
            "INSERT INTO work.dependency"
            " (org_id, project_id, before_id, after_id, kind, created_by)"
            " SELECT a.org_id, a.project_id, a.id, b.id, 'FS', :by FROM work.task a"
            " JOIN work.task b ON b.org_id = a.org_id AND b.project_id = a.project_id"
            "   AND b.number = a.number + 1 WHERE a.org_id = :org AND a.project_id = :p",
            **ids,
        )
    start = time.perf_counter()
    shown = await desk.preview()
    assert len(shown["shifts"]) == 1999
    took = time.perf_counter() - start
    assert took < 2, "far from the half second a real machine must keep: see the speed journey"
    done = await desk.save(token=shown["token"])
    assert done["tasks"] == 1999
    assert (await desk.call("POST", f"bulk-changes/{done['id']}/undo"))["tasks"] == 1999
    assert plan.ProjectPlan.model_validate(await desk.plan()).ends_on == MONDAY


async def another(desk: Desk, code: str) -> str:
    here = desk.project
    await desk.start(code)
    there, desk.project = desk.project, here
    return there


async def test_an_undone_move_closes_no_circle_through_its_old_parents(desk: Desk) -> None:
    p, q = await desk.task("P", 0, 9), await desk.task("Q", 0, 9)
    c = await desk.task("C", 0, 1, parent_id=p["id"])
    d = await desk.task("D", 2, 3, parent_id=q["id"])
    await desk.link(c, d)
    there = await another(desk, "OTH")
    body = {"tasks": picked(c, d), "to_project_id": there}
    done = await desk.call("POST", f"projects/{desk.project}/bulk-move", json=body)
    # Fine while C and D are away
    await desk.link(q, p)
    back = await desk.call("POST", f"bulk-changes/{done['id']}/undo")
    assert back["tasks"] == 2
    assert {s["code"] for s in back["skipped"]} == {"partly"}
    x, y = await desk.task("X", 0, 0), await desk.task("Y", 1, 1)
    await desk.link(x, y)


async def test_a_length_typed_by_hand_counts_when_the_task_moves_again(desk: Desk) -> None:
    t = await desk.task("T", None, 0)
    # It had no start, so there was no length to keep, and what was wished for stands
    wish = move(t, 0, 4, keep_days=True)
    await desk.save(wish, token=(await desk.preview(wish))["token"])
    assert (await desk.plan())["work_days"][t["id"]] == 5
    t = await desk.call("GET", f"tasks/{t['id']}")
    [shift] = (await desk.preview(move(t, 7, 7, keep_days=True)))["shifts"]
    assert shift["after"] == {"start_on": day(7), "due_on": day(11)}


async def test_a_phase_without_dates_settles_at_once(desk: Desk) -> None:
    a, b = await desk.task("A", 0, 1), await desk.task("B", 0, 0)
    phase = await desk.task("Phase", None, None)
    c = await desk.task("C", 0, 0, parent_id=phase["id"])
    await desk.link(a, c)
    await desk.link(phase, b, kind="SS")
    seen = await desk.preview()
    assert {s["task_id"]: s["after"]["start_on"] for s in seen["shifts"]} == {
        c["id"]: day(2), b["id"]: day(2),
    }  # fmt: skip
    await desk.save(token=seen["token"])
    assert (await desk.plan())["too_early"] == []


async def test_a_task_never_waits_for_what_it_is_part_of(desk: Desk) -> None:
    phase = await desk.task("Phase", None, None)
    c = await desk.task("C", 0, 0, parent_id=phase["id"])
    for one, other in ((phase, c), (c, phase)):
        for kind in ("FS", "SS", "FF", "SF"):
            refused = await desk.link(one, other, 422, kind=kind)
            assert refused["code"] == "circular_dependency"


async def test_a_mistyped_year_is_refused(desk: Desk) -> None:
    t = await desk.task("T", 0, 0)
    for year in ("0026", "2206"):
        refused = await desk.change(t, 422, due_on=f"{year}-03-09")
        assert refused["code"] == "invalid_request"


async def test_a_guest_does_not_learn_the_name_of_a_template(desk: Desk, world: World) -> None:
    body = {"name": "Hidden recipe", "project_id": desk.project, "roles": []}
    template = await desk.call("POST", "templates", 201, json=body)
    new = {"name": "Made", "code": "MADE", "template_version_id": template["newest"]["id"]}
    made = await desk.call("POST", "projects", 201, json=new)
    guest = await world.join(desk.org, "guest")
    # Already a guest here, so on the project at once
    on = await desk.call("POST", f"projects/{made['id']}/clients", json={"email": guest.email})
    assert [p["user_id"] for p in on["people"]] == [str(guest.id)]
    path = f"projects/{made['id']}/outline"
    assert (await desk.call("GET", path))["made_from"]["name"] == "Hidden recipe"
    assert (await guest.http.get(f"{desk.org.path}/{path}")).status_code == 404
    seen = await guest.http.get(f"{desk.org.path}/portal/projects/{made['id']}")
    assert seen.status_code == 200, seen.text
    assert "Hidden recipe" not in seen.text
