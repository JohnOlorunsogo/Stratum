"""VIW-2: filters, and the views people save of them."""

from typing import Any
from uuid import uuid7

import pytest

from tests.test_fields import add as add_field
from tests.test_work import change, new_task
from tests.world import Org, Person, World

# A Wednesday
TODAY = "2026-03-11"


async def shown(org: Org, who: Person | None = None, **wanted: Any) -> list[str]:
    """The titles that match, in order."""
    http = (who or org.owner).http
    where = {"project_id": org.project["id"]}
    r = await http.get(f"{org.path}/matching-tasks", params={**where, "today": TODAY, **wanted})
    assert r.status_code == 200, r.text
    tasks = (await http.get(f"{org.path}/tasks", params=where | {"limit": 200})).json()["items"]
    titles = {t["id"]: t["title"] for t in tasks}
    return [titles[i] for i in r.json()["ids"]]


async def test_each_kind_of_filter(world: World) -> None:
    org = await world.org("Filters")
    helper = await world.join(org, project_role="contributor")
    status = {s["name"]: s["id"] for s in org.project["statuses"]}
    phase = await add_field(org, "Phase", "choice", choices=["Draft", "Final"])
    checker = await add_field(org, "Checker", "person")
    draft, final = (c["id"] for c in phase["choices"])
    me, them = str(org.owner.id), str(helper.id)
    await new_task(org, title="Sitemap 50%", due_on="2026-03-10", owner_id=them, priority=0)
    await new_task(
        org, title="Late but done", due_on="2026-03-10", status_id=status["Done"], owner_id=me,
        label_ids=[org.label["id"]],
    )  # fmt: skip
    await new_task(org, title="Copy", due_on=TODAY, owner_id=None, custom={phase["id"]: draft})
    await new_task(org, title="Sunday", due_on="2026-03-15", owner_id=me,
                   custom={phase["id"]: final, checker["id"]: me})  # fmt: skip
    await new_task(org, title="Monday", due_on="2026-03-16", owner_id=me)
    binned = await new_task(org, title="Copy, binned")
    await org.owner.http.delete(f"{org.path}/tasks/{binned['id']}")

    all_ = ["First", "Sitemap 50%", "Late but done", "Copy", "Sunday", "Monday"]
    assert await shown(org) == all_
    assert await shown(org, q="COPY") == ["Copy"]
    assert await shown(org, q="0%") == ["Sitemap 50%"], "a percent sign is only a percent sign"
    assert await shown(org, q="WEB-3") == await shown(org, q="3") == ["Late but done"]
    assert await shown(org, status=[status["Done"], str(uuid7())]) == ["Late but done"]
    assert await shown(org, owner=["none"]) == ["Copy"]
    assert await shown(org, owner=[them, "none"]) == ["Sitemap 50%", "Copy"]
    assert await shown(org, helper, owner=["me"]) == ["Sitemap 50%"], "whoever asks"
    assert await shown(org, label=[org.label["id"]]) == ["Late but done"]
    assert await shown(org, priority=[0, 1]) == ["Sitemap 50%"]
    assert await shown(org, due="overdue") == ["Sitemap 50%"]
    assert await shown(org, due="today") == ["Copy"]
    assert await shown(org, due="week") == ["Copy", "Sunday"]
    assert await shown(org, due="none") == ["First"]
    assert await shown(org, field=[f"{phase['id']}:{draft}"]) == ["Copy"]
    either = [f"{phase['id']}:{draft}", f"{phase['id']}:{final}"]
    assert await shown(org, field=either) == ["Copy", "Sunday"]
    assert await shown(org, field=[*either, f"{checker['id']}:me"]) == ["Sunday"]
    assert "Copy" not in await shown(org, field=[f"{phase['id']}:none"])
    assert await shown(org, owner=["me"], due="week", q="sun") == ["Sunday"]


async def test_each_order(world: World) -> None:
    org = await world.org("Orders")
    status = {s["name"]: s["id"] for s in org.project["statuses"]}
    pages = await add_field(org, "Pages", "number")
    phase = await add_field(org, "Phase", "choice", choices=["Zeta", "Alpha"])
    zeta, alpha = (c["id"] for c in phase["choices"])
    checker = await add_field(org, "Checker", "person")
    await new_task(org, title="b", due_on="2026-04-02", priority=0, status_id=status["Done"],
                   custom={pages["id"]: 9, phase["id"]: alpha})  # fmt: skip
    await new_task(org, title="C", due_on="2026-04-01", estimate_secs=60, status_id=status["Ready"],
                   custom={pages["id"]: 10.5, phase["id"]: zeta})  # fmt: skip
    assert await shown(org, sort="title") == ["b", "C", "First"]
    assert await shown(org, sort="-number") == ["C", "b", "First"]
    assert await shown(org, sort="status") == ["First", "C", "b"]
    assert await shown(org, sort="priority") == ["b", "First", "C"]
    # What is empty comes last, either way round
    assert await shown(org, sort="due_on") == ["C", "b", "First"]
    assert await shown(org, sort="-due_on") == ["b", "C", "First"]
    assert await shown(org, sort="-estimate_secs") == ["C", "First", "b"]
    assert await shown(org, sort="start_on") == ["First", "b", "C"]
    assert await shown(org, sort=pages["id"]) == ["b", "C", "First"], "as numbers, not letters"
    assert await shown(org, sort=phase["id"]) == ["C", "b", "First"], "as the choices are listed"
    for gone in (checker["id"], str(uuid7())):
        assert await shown(org, sort=gone) == ["First", "b", "C"], "the order of the plan"


@pytest.mark.parametrize(
    "bad",
    [
        {"sort": "title; DROP TABLE work.task"}, {"sort": "description"}, {"owner": ["you"]},
        {"status": ["Done"]}, {"field": ["Phase:Draft"]}, {"due": "soon"}, {"priority": [4]},
        {"colour": "red"}, {"today": "tomorrow"}, {"q": ""},
    ],
)  # fmt: skip
async def test_a_filter_that_makes_no_sense(world: World, bad: dict[str, Any]) -> None:
    org = world.a
    where = {"project_id": org.project["id"], "today": TODAY}
    r = await org.owner.http.get(f"{org.path}/matching-tasks", params=where | bad)
    assert r.status_code == 422, r.text


def at(org: Org, view: dict[str, Any] | None = None) -> str:
    return f"{org.path}/projects/{org.project['id']}/views" + (f"/{view['id']}" if view else "")


async def save(org: Org, who: Person, name: str, shared: bool = False, **settings: Any) -> Any:
    return await who.http.post(
        at(org), json={"name": name, "shared": shared, "settings": settings}
    )  # fmt: skip


async def put(org: Org, who: Person, view: dict[str, Any], **body: Any) -> Any:
    now = {k: view[k] for k in ("name", "shared", "settings")}
    return await who.http.put(
        at(org, view), json=now | body, headers={"If-Match": f'"{view["version"]}"'}
    )


async def names(org: Org, who: Person) -> list[str]:
    r = await who.http.get(at(org))
    assert r.status_code == 200
    return [v["name"] for v in r.json()]


async def test_a_view_of_ones_own(world: World) -> None:
    org = await world.org("Own views")
    r = await save(org, org.viewer, "Mine", owner=["me"], sort="-due_on", group="status",
                   columns=["status", org.extra["id"]], show="board")  # fmt: skip
    assert r.status_code == 201, r.text
    mine = r.json()
    assert (mine["shared"], mine["settings"]["owner"]) == (False, ["me"])
    assert mine["settings"]["columns"] == ["status", org.extra["id"]]
    assert await names(org, org.viewer) == ["Hidden view", "Mine"]
    # Not even the owner of the organization learns of it
    assert await names(org, org.owner) == ["Hidden view"]
    assert (await put(org, org.owner, mine, name="Theirs")).status_code == 404
    assert (await org.owner.http.delete(at(org, mine))).status_code == 404
    # Another person may use the same name, but not the same person twice
    assert (await save(org, org.owner, "mine")).status_code == 201
    r = await save(org, org.viewer, "MINE")
    assert (r.status_code, r.json()["code"]) == (409, "view_taken")

    r = await put(org, org.viewer, mine, settings={"q": "copy"})
    assert (r.status_code, r.json()["version"], r.json()["settings"]["owner"]) == (200, 2, [])
    r = await put(org, org.viewer, mine, name="Old")
    assert (r.status_code, r.json()["current"]["version"]) == (412, 2)
    assert (await org.viewer.http.delete(at(org, mine))).status_code == 204
    assert await names(org, org.viewer) == ["Hidden view"]


async def test_only_leads_and_managers_share(world: World) -> None:
    org = await world.org("Sharing")
    contributor = await world.join(org, project_role="contributor")
    manager = await world.join(org, project_role="manager")
    for who, status in ((org.member, 404), (org.viewer, 403), (contributor, 403)):
        assert (await save(org, who, "For all", shared=True)).status_code == status
        assert (await put(org, who, org.view, name="Taken over")).status_code == status
        assert (await who.http.delete(at(org, org.view))).status_code == status
    own = (await save(org, contributor, "Ours", q="x")).json()
    assert (await put(org, contributor, own, shared=True)).status_code == 403
    mine = (await save(org, manager, "Weekly", q="x")).json()
    r = await put(org, manager, mine, shared=True)
    assert r.status_code == 200, r.text
    assert await names(org, org.viewer) == ["Hidden view", "Weekly"]
    # Anyone who may share can look after it, and take it back
    r = await put(org, org.owner, r.json(), shared=False)
    assert r.status_code == 200
    assert await names(org, manager) == ["Hidden view"]
    assert await names(org, org.owner) == ["Hidden view", "Weekly"]


async def test_a_view_outlives_what_it_names(world: World) -> None:
    org = await world.org("Outliving")
    phase = await add_field(org, "Phase", "choice", choices=["Draft"])
    draft = phase["choices"][0]["id"]
    await change(org, org.owner, org.task, 1, custom={phase["id"]: draft})
    wanted = {"field": [f"{phase['id']}:{draft}"], "sort": phase["id"]}
    assert (await save(org, org.owner, "Drafts", **wanted)).status_code == 201
    assert await shown(org, **wanted) == ["First"]
    await org.owner.http.delete(f"{org.path}/projects/{org.project['id']}/fields/{phase['id']}")
    assert await names(org, org.owner) == ["Hidden view", "Drafts"]
    assert await shown(org, **wanted) == []
