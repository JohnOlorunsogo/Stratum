"""DSH-1: how a project stands, on one page."""

from typing import Any

from tests.test_approvals import client, wanted
from tests.test_files import ask
from tests.test_work import change, new_task
from tests.world import Org, Person, World

TODAY = "2031-03-10"


async def stands(org: Org, who: Person, want: int = 200) -> Any:
    return await ask(org, who, f"/projects/{org.project['id']}/summary?today={TODAY}", want)


def names(found: list[Any]) -> list[str]:
    return [t["title"] for t in found]


async def test_a_project_on_one_page(world: World) -> None:
    org = await world.org("Dashboard")
    before = await stands(org, org.owner)
    view = (await org.owner.http.get(f"{org.path}/projects/{org.project['id']}")).json()
    status = {s["category"]: s["id"] for s in view["statuses"]}
    whole = await new_task(org, title="Whole", due_on="2031-03-01")
    await new_task(org, title="Part one", parent_id=whole["id"], due_on="2031-03-09")
    part = await new_task(org, title="Part two", parent_id=whole["id"])
    await change(org, org.owner, part, 1, status_id=status["done"])
    await new_task(org, title="Due today", due_on=TODAY)
    gone = await new_task(org, title="Dropped", due_on="2031-01-01")
    await change(org, org.owner, gone, 1, status_id=status["cancelled"])
    now = await stands(org, org.owner)
    # The whole counts through its parts, and what was dropped does not count at all
    assert now["tasks"] - before["tasks"] == 3
    assert now["tasks_done"] - before["tasks_done"] == 1
    assert now["late"] == 2
    assert names(now["late_items"]) == ["Whole", "Part one"]


async def test_milestones_and_the_client(world: World, settle: Any) -> None:
    org = await world.org("Milestones")
    view = (await org.owner.http.get(f"{org.path}/projects/{org.project['id']}")).json()
    done = next(s["id"] for s in view["statuses"] if s["category"] == "done")
    kim = await client(world, org, "Kim")
    for title, due in (("Third", "2031-05-01"), ("Second", "2031-04-01"), ("Late", "2031-03-01")):
        await new_task(org, title=title, milestone=True, due_on=due)
    for title, due in (("Old", "2031-01-01"), ("Older", "2030-01-01")):
        task = await new_task(org, title=title, milestone=True, due_on=due)
        await change(org, org.owner, task, 1, status_id=done)
    undated = await new_task(org, title="Some day", milestone=True)
    await wanted(org, task_id=undated["id"])
    turn = await new_task(org, title="Send the logo")
    await change(org, org.owner, turn, 1, client_visible=True, waits_for_client=True)
    await settle()
    now = await stands(org, org.owner)
    assert names(now["milestone_items"]) == ["Late", "Second", "Third", "Some day", "Old", "Older"]
    assert (now["milestones"], now["milestones_done"]) == (6, 2)
    assert [m["late"] for m in now["milestone_items"]] == [True, *[False] * 5]
    assert sorted(names(now["waiting_items"])) == ["Send the logo", "Some day"]
    assert now["waiting"] == 2
    await stands(org, kim, 404)
