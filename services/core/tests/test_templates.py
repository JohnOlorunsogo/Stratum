"""Templates, copying a project, and what comes along, through the API."""

from datetime import date, timedelta
from itertools import combinations
from typing import Any
from uuid import uuid7

import pytest
from hypothesis import given
from hypothesis import strategies as st

from core.work import schedule, starter_plans, starters, workflow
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

KEYS = list(starter_plans.every())


async def test_a_new_organization_has_plans_to_begin_with(desk: Desk) -> None:
    offered = await desk.call("GET", "starters")
    assert [s["key"] for s in offered if s["key"] in ("website", "brand", "advice")] == [
        "advice", "brand", "website",
    ]  # fmt: skip
    assert len(offered) == len(KEYS) >= 100
    order = [(s["category"].casefold(), s["name"].casefold()) for s in offered]
    assert order == sorted(order)
    assert "tasks" not in offered[0], "there are too many to send all of each"


@pytest.mark.parametrize("key", KEYS)
async def test_every_starter_makes_a_project(world: World, key: str) -> None:
    # One each, because someone may only make so many projects in a minute
    desk = Desk(world, await world.org("Starters"))
    seen = await desk.call("GET", f"starters/{key}")
    made = await make(desk, "MADE", starter=key, start_on=day(0))
    found = await tasks_of(desk, made["id"])
    assert set(found) == {t["title"] for t in seen["tasks"]}
    assert len(found) == len(seen["tasks"]) == seen["outline"]["tasks"]
    assert min(t["start_on"] for t in found.values() if t["start_on"]) == day(0)
    assert max(t["due_on"] for t in found.values()) == made["due_on"]
    assert all(t["role"] or t["children"] for t in found.values())
    draft = starters.draft(key)
    there = await desk.call("GET", f"projects/{made['id']}")
    assert [(s["name"], s["category"]) for s in there["statuses"]] == draft.statuses
    assert {x["name"] for x in there["labels"]} == set(draft.labels)
    assert [(f["name"], f["kind"]) for f in there["fields"]] == [
        (f.name, f.kind) for f in draft.fields
    ]
    # As planned: nothing lies earlier than what it waits for allows
    plan = await desk.call("GET", f"projects/{made['id']}/plan")
    assert len(plan["dependencies"]) == len(draft.links)
    assert plan["too_early"] == []
    assert 0 in plan["slack"].values()
    # And it can become a template of their own
    desk.project = made["id"]
    await save(desk, name=seen["name"])


@pytest.mark.parametrize("key", KEYS)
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
    assert schedule.circle({i.id: i.parent for i in items}, links) is None
    assert schedule.plan(items, links, Calendar(), {}).changed == {}


@pytest.mark.parametrize("key", KEYS)
def test_starters_say_enough_and_not_too_much(key: str) -> None:
    """What the forms of the app hold people to holds for these too."""
    plan, draft = starter_plans.every()[key], starters.draft(key)
    # What a new project takes as `starter`
    assert len(key) <= 40
    assert 3 <= len(plan.name) <= 60
    assert 20 <= len(plan.description) <= 130
    assert plan.description.endswith(".")
    assert plan.words
    phases = [i for i, t in enumerate(draft.tasks) if t.parent is None]
    assert 3 <= len(phases) <= 8
    assert 15 <= len(draft.tasks) <= 60, "enough to be of use, and few enough to read"
    assert any(t.milestone for t in draft.tasks)
    titles = [t.title for t in draft.tasks]
    assert len(set(titles)) == len(titles)
    assert max(map(len, titles)) <= 80
    waiting = {d.after for d in draft.links}
    for i, t in enumerate(draft.tasks):
        assert (t.start or 0) >= 0
        if not t.role:
            continue
        assert i in waiting or i < phases[1], f"nothing leads to {t.title}"
        if not t.milestone:
            assert 1 <= (t.days or 0) <= 260, t.title
        if t.estimate_secs:
            # The largest are whole crews, day and night
            assert t.estimate_secs / 3600 / (t.days or 1) <= 450, t.title
    assert {t.role for t in draft.tasks if t.role} == {r.key for r in draft.roles}
    names = [name for name, _ in draft.statuses]
    assert len({n.casefold() for n in names}) == len(names)
    assert max(len(n) for n in [*names, *draft.labels]) <= 50
    kinds = [kind for _, kind in draft.statuses]
    assert kinds == sorted(kinds, key=workflow.ORDER.index)
    assert set(kinds) >= {"backlog", "active", "done", "cancelled"}
    for f in draft.fields:
        assert 1 <= len(f.name) <= 60
        assert (f.kind == "choice") == bool(f.choices)
        assert len({c.casefold() for c in f.choices}) == len(f.choices)


def test_no_starter_is_another_with_other_nouns() -> None:
    titles = {k: {t.title for t in starters.draft(k).tasks if t.role} for k in KEYS}
    alike = [
        (a, b) for a, b in combinations(KEYS, 2)
        if len(titles[a] & titles[b]) > 0.2 * min(len(titles[a]), len(titles[b]))
    ]  # fmt: skip
    assert alike == []
    names = [starter_plans.every()[k].name.casefold() for k in KEYS]
    assert len(set(names)) == len(names)


def written(*tasks: str) -> str:
    return "\n".join(("Crafts", "= vase: Vase", "One vase.", "Make", *(f"  {t}" for t in tasks)))


def test_how_a_starter_is_written() -> None:
    text = """Crafts
= vase: Vase
One vase.
words: pot, clay
statuses: To do=backlog, Doing=active, Done=done, Dropped=cancelled
field: Glaze = White, Blue
field: Weight: number

Make
  clay: Knead the clay | Potter | 2d 6h
    > Until it holds no air.
  shape: Shape it
    base: Base | Potter | 3d | after clay+1 | !high | #Wheel | Glaze = Blue | Weight = 900
    neck: Neck | Potter | 1d 2h | after FF base
  dry: Dry | Potter | milestone | after shape
"""
    [(key, plan)] = starter_plans.read(text, "crafts.txt")
    assert (key, plan.category, plan.words) == ("vase", "Crafts", ["pot", "clay"])
    assert plan.statuses[0] == ("To do", "backlog")
    make_, clay, shape, base, neck, dry = plan.tasks
    assert [t.parent for t in plan.tasks] == [None, 0, 0, 2, 2, 0]
    assert (clay.start, clay.due, clay.estimate_secs) == (0, 1, 6 * 3600)
    assert "no air" in str(clay.description)
    assert (base.start, base.due, base.estimate_secs) == (3, 5, None)
    assert (base.priority, base.labels, base.custom) == (1, [0], {"0": 1, "1": 900})
    # Ends together with the base
    assert (neck.start, neck.due) == (5, 5)
    assert (shape.start, shape.due, shape.days) == (3, 5, 3)
    assert (dry.start, dry.due, dry.milestone) == (None, 5, True)
    assert (make_.start, make_.due) == (0, 5)


@pytest.mark.parametrize(
    ("text", "said"),
    [
        (written("a: One | Potter | 1d | after b"), "b"),
        (written("a: One | Potter | 1d", "a: Two | Potter | 1d"), "two called a"),
        (written("a: One | Potter | soon"), "how long"),
        (written("a: One | Potter | 1d", "b: Two | Potter | 1d | after SS a, FF a"), "one link"),
        (written("a: One | Potter | 1d | Color = Red"), "no such field"),
        (written("a: One | Potter | 1d", "  b: Two | Potter | 1d"), "not under anything"),
        (written("a: One"), "nothing is under"),
        (written(" a: One | Potter | 1d"), "indent"),
        ("Crafts\nMake", "begins with ="),
    ],
)
def test_a_mistake_in_a_starter_is_found(text: str, said: str) -> None:
    with pytest.raises(ValueError, match=said):
        list(starter_plans.read(text, "crafts.txt"))


async def test_only_plans_there_are(desk: Desk) -> None:
    assert (await make(desk, "NO", 422, starter="castle"))["code"] == "unknown_template"
    await desk.call("GET", "starters/castle", 404)
    both = {"starter": "website", "copy_of": desk.project}
    assert (await make(desk, "NO", 422, **both))["code"] == "invalid_request"
