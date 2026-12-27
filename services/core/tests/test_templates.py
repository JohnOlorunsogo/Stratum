"""Templates, copying a project, and what comes along, through the API."""

from datetime import date, timedelta
from typing import Any
from uuid import uuid7

import pytest
from hypothesis import given
from hypothesis import strategies as st

from core.work import schedule, starters
from core.work.schedule import Calendar, Ruler
from tests.test_planning import Desk, day
from tests.world import World

days = st.dates(date(2025, 1, 1), date(2027, 12, 31))
calendars = st.builds(
    Calendar,
    st.frozensets(st.integers(0, 6), min_size=1),
    st.frozensets(st.dates(date(2026, 6, 1), date(2026, 7, 31)), max_size=20),
)


@given(calendar=calendars, origin=days, other=days)
def test_a_ruler_counts_working_days_both_ways(
    calendar: Calendar, origin: date, other: date
) -> None:
    ruler = Ruler(calendar, origin)
    first, last = ruler.first(other), ruler.last(other)
    assert ruler.day(first) >= other >= ruler.day(last)
    assert first - last == (0 if calendar.works(other) else 1)
    assert calendar.works(ruler.day(first))
    # Nothing is skipped in between
    step = timedelta(days=1)
    a, b = sorted((ruler.day(0), ruler.day(first)))
    between = sum(calendar.works(a + n * step) for n in range((b - a).days))
    assert between == abs(first)


@pytest.fixture
async def desk(world: World) -> Desk:
    d = Desk(world, await world.org("Templates"))
    await d.start()
    return d


async def tasks_of(desk: Desk, project: str) -> dict[str, Any]:
    found = await desk.call("GET", "tasks", params={"project_id": project, "limit": 100})
    return {t["title"]: t for t in found["items"]}


async def save(desk: Desk, name: str = "Launch", want: int = 201, **roles: str) -> Any:
    seen = await desk.call("GET", f"projects/{desk.project}/outline")
    named = [{"key": r["key"], "name": roles.get(r["key"], r["name"] or "Lead")}
             for r in seen["roles"]]  # fmt: skip
    body = {"name": name, "project_id": desk.project, "roles": named}
    return await desk.call("POST", "templates", want, json=body)


async def make(desk: Desk, code: str, want: int = 201, **more: Any) -> Any:
    body = {"name": f"Made {code}", "code": code, **more}
    return await desk.call("POST", "projects", want, json=body)


async def test_a_template_becomes_a_dated_project(desk: Desk, world: World) -> None:
    designer = await world.join(desk.org)
    await desk.call(
        "POST", f"projects/{desk.project}/members", 201,
        json={"id": str(designer.id), "role": "contributor"},
    )  # fmt: skip
    project = f"projects/{desk.project}"
    label = await desk.call("POST", f"{project}/labels", 201, json={"name": "Print"})
    size = await desk.call(
        "POST", f"{project}/fields", 201,
        json={"name": "Size", "kind": "choice", "choices": ["S", "L"]},
    )  # fmt: skip
    who = await desk.call(
        "POST", f"{project}/fields", 201, json={"name": "Buyer", "kind": "person"}
    )  # fmt: skip
    large = size["choices"][1]["id"]
    owner = str(desk.org.owner.id)
    phase = await desk.task("Phase", 0, 8)
    design = await desk.task(
        "Design", 1, 4, parent_id=phase["id"], owner_id=str(designer.id),
        label_ids=[label["id"]], estimate_secs=7200, custom={size["id"]: large, who["id"]: owner},
    )  # fmt: skip
    # Friday to Monday: two days of work
    build = await desk.task("Build", 4, 7, parent_id=phase["id"], owner_id=owner)
    launch = await desk.task("Launch", None, 9, milestone=True, owner_id=owner)
    dropped = await desk.task("Dropped", 0, 1, owner_id=owner)
    detail = await desk.call("GET", project)
    status = {s["name"]: s["id"] for s in detail["statuses"]}
    await desk.change(dropped, status_id=status["Cancelled"])
    await desk.change(design, status_id=status["Done"])
    await desk.link(design, build, lag_days=-1)
    await desk.link(build, launch)

    seen = await desk.call("GET", f"{project}/outline")
    assert (seen["tasks"], seen["days"], seen["made_from"]) == (4, 8, None)
    assert {(r["user_id"], r["name"], r["tasks"]) for r in seen["roles"]} == {
        (owner, None, 3), (str(designer.id), None, 1),
    }  # fmt: skip
    keys = {r["user_id"]: r["key"] for r in seen["roles"]}
    template = await save(
        desk, **{keys[owner]: "Developer", keys[str(designer.id)]: "Designer"}
    )  # fmt: skip
    newest = template["newest"]
    assert newest["number"] == 1
    assert [(r["name"], r["user_id"]) for r in newest["outline"]["roles"]] == [
        ("Developer", None), ("Designer", None),
    ]  # fmt: skip

    # Three weeks later, with Good Friday off, and only one of the two known yet
    monday = 21
    calendar = await desk.call(
        "POST", "calendars", 201,
        json={"name": "Easter", "weekdays": [0, 1, 2, 3, 4], "is_default": True,
              "holidays": [{"day": day(25), "name": "Good Friday"}]},
    )  # fmt: skip
    assert calendar["is_default"]
    made = await make(
        desk, "NEW", template_version_id=newest["id"], start_on=day(monday),
        people=[{"key": "role:developer", "user_id": str(designer.id)}],
    )  # fmt: skip
    assert (made["start_on"], made["status"]) == (day(monday), "planned")
    tasks = await tasks_of(desk, made["id"])
    assert set(tasks) == {"Phase", "Design", "Build", "Launch"}
    dates = {t["title"]: (t["start_on"], t["due_on"]) for t in tasks.values()}
    assert dates == {
        "Phase": (day(21), day(30)),
        # The same four days of work, over the holiday and the weekend
        "Design": (day(22), day(28)),
        "Build": (day(28), day(29)),
        "Launch": (None, day(31)),
    }
    by_role = {t["title"]: (t["role"], t["owner_id"]) for t in tasks.values()}
    assert by_role == {
        "Phase": ("Developer", str(designer.id)), "Design": ("Designer", None),
        "Build": ("Developer", str(designer.id)), "Launch": ("Developer", str(designer.id)),
    }  # fmt: skip
    assert tasks["Build"]["parent_id"] == tasks["Phase"]["id"]
    assert tasks["Launch"]["milestone"]
    there = await desk.call("GET", f"projects/{made['id']}")
    backlog = there["statuses"][0]["id"]
    assert {t["status_id"] for t in tasks.values()} == {backlog}
    assert tasks["Design"]["label_ids"] == [there["labels"][0]["id"]]
    fields = {f["name"]: f for f in there["fields"]}
    assert tasks["Design"]["custom"] == {fields["Size"]["id"]: fields["Size"]["choices"][1]["id"]}
    assert tasks["Design"]["estimate_secs"] == 7200
    plan = await desk.call("GET", f"projects/{made['id']}/plan")
    assert {(d["kind"], d["lag_days"]) for d in plan["dependencies"]} == {("FS", -1), ("FS", 0)}
    assert plan["too_early"] == []
    on = await desk.call("GET", f"projects/{made['id']}/members")
    assert {(m["principal_id"], m["role"]) for m in on["members"]} == {
        (owner, "lead"), (str(designer.id), "contributor"),
    }  # fmt: skip


async def test_a_new_version_leaves_everything_made_before_alone(desk: Desk) -> None:
    await desk.task("One", 0, 1)
    template = await save(desk)
    first = template["newest"]["id"]
    made = await make(desk, "OLD", template_version_id=first, start_on=day(0))
    # Changed the way anyone would: a project from it, with something more
    trial = await make(desk, "TRIAL", template_version_id=first, start_on=day(0))
    await desk.call("POST", "tasks", 201, json={"project_id": trial["id"], "title": "Two"})
    seen = await desk.call("GET", f"projects/{trial['id']}/outline")
    assert [(r["name"], r["tasks"]) for r in seen["roles"]] == [("Lead", 1), (None, 1)]
    body = {"project_id": trial["id"],
            "roles": [{"key": r["key"], "name": "Lead"} for r in seen["roles"]]}  # fmt: skip
    after = await desk.call("POST", f"templates/{template['id']}/versions", 201, json=body)
    assert [v["number"] for v in after["versions"]] == [2, 1]
    assert [v["outline"]["tasks"] for v in after["versions"]] == [2, 1]
    assert set(await tasks_of(desk, made["id"])) == {"One"}
    outline = await desk.call("GET", f"projects/{made['id']}/outline")
    assert outline["made_from"] == {
        "template_id": template["id"], "name": "Launch", "number": 1, "newest_number": 2,
    }  # fmt: skip
    # The first version still makes what it always made
    again = await make(desk, "AGAIN", template_version_id=first, start_on=day(0))
    assert set(await tasks_of(desk, again["id"])) == {"One"}

    # Removing the template takes nothing from the projects
    await desk.call("DELETE", f"templates/{template['id']}", 204)
    assert set(await tasks_of(desk, made["id"])) == {"One"}
    outline = await desk.call("GET", f"projects/{made['id']}/outline")
    assert outline["made_from"] is None


async def test_roles_survive_being_empty_and_being_shared(desk: Desk, world: World) -> None:
    other = await world.join(desk.org)
    owner = str(desk.org.owner.id)
    await desk.call(
        "POST", f"projects/{desk.project}/members", 201,
        json={"id": str(other.id), "role": "contributor"},
    )  # fmt: skip
    await desk.task("Mine", 0, 0, owner_id=owner)
    await desk.task("Yours", 0, 0, owner_id=str(other.id))
    seen = await desk.call("GET", f"projects/{desk.project}/outline")
    # One name for both joins them
    template = await save(desk, **{r["key"]: "Writer" for r in seen["roles"]})
    assert [(r["name"], r["tasks"]) for r in template["newest"]["outline"]["roles"]] == [
        ("Writer", 2)
    ]
    # Nobody chosen: the role is still known when the project becomes the next version
    made = await make(desk, "EMPTY", template_version_id=template["newest"]["id"])
    tasks = await tasks_of(desk, made["id"])
    assert {t["owner_id"] for t in tasks.values()} == {None}
    assert {t["due_on"] for t in tasks.values()} == {None}, "no start, so no dates"
    outline = await desk.call("GET", f"projects/{made['id']}/outline")
    assert [(r["name"], r["user_id"], r["tasks"]) for r in outline["roles"]] == [
        ("Writer", None, 2)
    ]


async def test_an_owner_who_is_away_gets_longer_and_others_wait(desk: Desk, world: World) -> None:
    first = await desk.task("First", 0, 1, owner_id=str(desk.org.owner.id))
    other = await world.join(desk.org)
    await desk.call(
        "POST", f"projects/{desk.project}/members", 201,
        json={"id": str(other.id), "role": "contributor"},
    )  # fmt: skip
    second = await desk.task("Second", 2, 2, owner_id=str(other.id))
    await desk.link(first, second)
    me = str(desk.org.owner.id)
    await desk.call(
        "POST", f"members/{me}/time-off", 201, json={"first_on": day(8), "last_on": day(9)}
    )
    made = await make(
        desk, "AWAY", copy_of=desk.project, start_on=day(7),
        people=[{"key": f"user:{me}", "user_id": me}],
    )  # fmt: skip
    tasks = await tasks_of(desk, made["id"])
    assert (tasks["First"]["start_on"], tasks["First"]["due_on"]) == (day(7), day(10))
    assert (tasks["Second"]["start_on"], tasks["Second"]["due_on"]) == (day(11), day(11))


async def test_copying_needs_only_to_see_the_project(desk: Desk, world: World) -> None:
    await desk.task("One", 0, 1)
    viewer = await world.join(desk.org)
    await desk.call(
        "POST", f"projects/{desk.project}/members", 201,
        json={"id": str(viewer.id), "role": "viewer"},
    )  # fmt: skip
    body = {"name": "Copy", "code": "COPY", "copy_of": desk.project}
    r = await viewer.http.post(f"{desk.org.path}/projects", json=body)
    assert r.status_code == 201, r.text
    assert r.json()["lead_id"] == str(viewer.id)
    stranger = await world.join(desk.org)
    r = await stranger.http.post(f"{desk.org.path}/projects", json=body | {"code": "COPY2"})
    assert r.status_code == 404
    # But a template is for everyone, so only a lead makes one
    r = await viewer.http.post(
        f"{desk.org.path}/templates", json={"name": "Leak", "project_id": desk.project}
    )
    assert r.status_code == 403


async def test_what_is_refused(desk: Desk, world: World) -> None:
    await desk.task("One", 0, 1, owner_id=str(desk.org.owner.id))
    body = {"name": "Launch", "project_id": desk.project}
    r = await desk.call("POST", "templates", 409, json=body)
    assert r["code"] == "roles_changed"
    template = await save(desk)
    assert (await save(desk, "launch", 409))["code"] == "name_taken"
    version = template["newest"]["id"]
    stranger = await world.person("Stranger")
    for more, code in (
        ({"copy_of": desk.project}, "invalid_request"),
        ({"people": [{"key": "role:nobody", "user_id": str(desk.org.owner.id)}]}, "unknown_role"),
        ({"people": [{"key": "role:lead", "user_id": str(stranger.id)}]}, "not_a_member"),
    ):
        r = await make(desk, "NO", 422, template_version_id=version, **more)
        assert r["code"] == code
    head = {"If-Match": '"7"'}
    path = f"templates/{template['id']}"
    r = await desk.call("PUT", path, 412, json={"name": "Other"}, headers=head)
    assert r["current"]["name"] == "Launch"


async def test_what_was_under_a_cancelled_task_goes_up(desk: Desk) -> None:
    top = await desk.task("Top", None, None)
    middle = await desk.task("Middle", None, None, parent_id=top["id"])
    await desk.task("Low", None, None, parent_id=middle["id"])
    statuses = (await desk.call("GET", f"projects/{desk.project}"))["statuses"]
    gone = next(s["id"] for s in statuses if s["category"] == "cancelled")
    await desk.change(middle, status_id=gone)
    made = await make(desk, "UP", copy_of=desk.project)
    tasks = await tasks_of(desk, made["id"])
    assert set(tasks) == {"Top", "Low"}
    assert tasks["Low"]["parent_id"] == tasks["Top"]["id"]


# --- plans that come with Stratum -------------------------------------------


async def test_a_new_organization_has_plans_to_begin_with(desk: Desk) -> None:
    offered = await desk.call("GET", "starters")
    assert len(offered) >= 3
    for i, s in enumerate(offered):
        made = await make(desk, f"ST{i}", starter=s["key"], start_on=day(0))
        found = await tasks_of(desk, made["id"])
        assert len(found) == s["outline"]["tasks"]
        assert min(t["start_on"] for t in found.values() if t["start_on"]) == day(0)
        assert max(t["due_on"] for t in found.values()) == made["due_on"]
        assert all(t["role"] or t["children"] for t in found.values())
        # As planned: nothing lies earlier than what it waits for allows
        plan = await desk.call("GET", f"projects/{made['id']}/plan")
        assert plan["too_early"] == []
        assert 0 in plan["slack"].values()
        # And it can become a template of their own
        desk.project = made["id"]
        await save(desk, name=s["name"])


@pytest.mark.parametrize("key", list(starters._PLANS))
def test_starters_need_no_rearranging(key: str) -> None:
    draft = starters.draft(key)
    ids = [uuid7() for _ in draft.tasks]
    ruler = Ruler(Calendar(), date(2026, 3, 9))
    items = [
        schedule.Item(
            ids[i], None if t.start is None else ruler.day(t.start),
            None if t.due is None else ruler.day(t.due), t.days, t.milestone, "open", None,
            None if t.parent is None else ids[t.parent],
        )
        for i, t in enumerate(draft.tasks)
    ]  # fmt: skip
    links = [schedule.Link(ids[d.before], ids[d.after], d.kind, d.lag) for d in draft.links]
    assert schedule.plan(items, links, Calendar(), {}).changed == {}


async def test_only_plans_there_are(desk: Desk) -> None:
    assert (await make(desk, "NO", 422, starter="castle"))["code"] == "unknown_template"
    both = {"starter": "website", "copy_of": desk.project}
    assert (await make(desk, "NO", 422, **both))["code"] == "invalid_request"
