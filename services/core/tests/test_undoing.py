"""Nothing is lost or misread along the way: in undo, the trash, moves and imports. Each of these
went wrong once, in a review."""

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

import pytest

from core.kit.db import Module
from core.work import cells
from tests.test_bulk import bulk, listed, now, past, project_of, undo, why
from tests.test_fields import add as add_field
from tests.test_imports import bring_in, check, sheet
from tests.test_teams import put
from tests.test_trash import empty_all
from tests.test_work import change, new_task
from tests.world import Org, World


async def _set(world: World, org: Org, sql: str, **values: Any) -> None:
    async with world.run.db.transaction(Module.WORK, org_id=org.id) as tx:
        await tx.run(sql, **values)


async def edit(org: Org, task: dict[str, Any], **values: Any) -> None:
    r = await change(org, org.owner, task, (await now(org, task))["version"], **values)
    assert r.status_code == 200, r.text


async def _delete(org: Org, task: dict[str, Any]) -> None:
    r = await org.owner.http.delete(f"{org.path}/tasks/{task['id']}")
    assert r.status_code == 204, r.text


async def test_undo_leaves_what_someone_deleted_later(world: World) -> None:
    org = await world.org("Deleted twice")
    a, b = await new_task(org, title="A"), await new_task(org, title="B")
    done = await bulk(org, "trash", [a, b])
    await org.owner.http.post(f"{org.path}/tasks/{a['id']}/restore")
    await _delete(org, a)
    back = await undo(org, done["id"])
    assert (back["tasks"], len(back["skipped"])) == (1, 1)
    assert "A" not in [t["title"] for t in await listed(org)]
    assert (await now(org, b))["title"] == "B"


async def test_a_purged_task_leaves_nothing_anywhere(world: World) -> None:
    org = await world.org("Purged")
    task = await new_task(org, title="Secret")
    await edit(org, task, title="Another secret")
    to = await project_of(org, "Next")
    moved = await bulk(org, "move", [await now(org, task)], to_project_id=to["id"])
    assert moved["tasks"] == 1
    await org.owner.http.delete(f"{org.path}/projects/{to['id']}")
    await _set(
        world, org, "UPDATE work.project SET deleted_at = now() - interval '31 days' WHERE id = :p",
        p=UUID(to["id"]),
    )  # fmt: skip
    await empty_all(world)
    async with world.run.db.transaction(Module.WORK, org_id=org.id) as tx:
        left = await tx.value(
            "SELECT count(*) FROM work.change WHERE task_id = :t", t=UUID(task["id"])
        )
        # The project it came from is still there, with its own history
        kept = await tx.value(
            "SELECT count(*) FROM work.change WHERE project_id = :p", p=UUID(org.project["id"])
        )
    assert left == 0
    assert kept > 0


@pytest.mark.parametrize("how", ["edit", "move"])
async def test_undo_keeps_when_a_task_was_completed(world: World, how: str) -> None:
    org = await world.org("Completed")
    status = {s["name"]: s["id"] for s in org.project["statuses"]}
    task = await new_task(org, status_id=status["Done"])
    long_ago = datetime.now(UTC) - timedelta(days=90)
    await _set(
        world, org, "UPDATE work.task SET completed_at = :at WHERE id = :t",
        at=long_ago, t=UUID(task["id"]),
    )  # fmt: skip
    if how == "edit":
        done = await bulk(org, "edit", [task], values={"status_id": status["Ready"]})
    else:
        to = await project_of(org, "Next")
        ready = next(s["id"] for s in to["statuses"] if s["name"] == "Ready")
        done = await bulk(
            org, "move", [task], to_project_id=to["id"], statuses={status["Done"]: ready}
        )
    assert (await now(org, task))["completed_at"] is None
    assert (await undo(org, done["id"]))["tasks"] == 1
    back = await now(org, task)
    assert back["status_id"] == status["Done"]
    assert datetime.fromisoformat(back["completed_at"]) == long_ago


async def test_undo_puts_back_all_that_it_can(world: World) -> None:
    org = await world.org("In part")
    leaver = await world.join(org, project_role="contributor")
    field = await add_field(org, "Pages", "number")
    task = await new_task(
        org, owner_id=str(leaver.id), priority=1, due_on="2027-01-05", custom={field["id"]: 7}
    )
    done = await bulk(
        org, "edit", [task],
        values={"owner_id": None, "priority": 3, "due_on": None, "custom": {field["id"]: None}},
    )  # fmt: skip
    assert done["tasks"] == 1
    path = f"{org.path}/projects/{org.project['id']}"
    r = await org.owner.http.delete(f"{path}/members/{leaver.id}")
    assert r.status_code == 204
    r = await org.owner.http.delete(f"{path}/fields/{field['id']}", headers={"If-Match": '"1"'})
    assert r.status_code == 204, r.text
    back = await undo(org, done["id"])
    assert (back["tasks"], list(why(back).values())) == (1, ["partly"])
    after = await now(org, task)
    assert (after["priority"], after["due_on"], after["owner_id"]) == (1, "2027-01-05", None)


async def test_undo_leaves_dates_that_do_not_fit_any_more(world: World) -> None:
    org = await world.org("Dates")
    task = await new_task(org, priority=1, due_on="2027-01-05")
    done = await bulk(org, "edit", [task], values={"due_on": "2027-03-05", "priority": 3})
    await edit(org, task, start_on="2027-02-01")
    back = await undo(org, done["id"])
    assert (back["tasks"], list(why(back).values())) == (1, ["dates_out_of_order"])
    after = await now(org, task)
    assert (after["priority"], after["due_on"]) == (1, "2027-03-05")


async def test_undoing_a_move_never_makes_a_fourth_level(world: World) -> None:
    org = await world.org("Levels")
    to = await project_of(org, "Next")
    top, up = await new_task(org, title="Q"), await new_task(org, title="P")
    task = await new_task(org, title="T", parent_id=up["id"])
    child = await new_task(org, title="C", parent_id=task["id"])
    done = await bulk(org, "move", [task], to_project_id=to["id"])
    await edit(org, up, parent_id=top["id"])
    assert (await undo(org, done["id"]))["tasks"] == 2
    assert (await now(org, task))["parent_id"] is None
    assert (await now(org, child))["parent_id"] == task["id"]


async def test_a_subtask_in_the_trash_finds_its_parent_again(world: World) -> None:
    org = await world.org("Behind")
    to = await project_of(org, "Next")
    parent = await new_task(org, title="Parent")
    child = await new_task(org, title="Child", parent_id=parent["id"])
    await _delete(org, child)
    done = await bulk(org, "move", [await now(org, parent)], to_project_id=to["id"])
    await undo(org, done["id"])
    r = await org.owner.http.post(f"{org.path}/tasks/{child['id']}/restore")
    assert r.json()["parent_id"] == parent["id"]
    # Both changes are in its history, by name
    said = [(b, a) for f, b, a in await past(org, child) if f == "parent_id"]
    names = [((b or {}).get("title"), (a or {}).get("title")) for b, a in said]
    assert names == [(None, "Parent"), ("Parent", None)]


async def test_removing_a_label_is_told_to_its_tasks(world: World) -> None:
    org = await world.org("Label gone")
    path = f"{org.path}/projects/{org.project['id']}/labels"
    a, b = [(await org.owner.http.post(path, json={"name": n})).json()["id"] for n in ("Aa", "Bb")]
    both, one = await new_task(org, label_ids=[a, b]), await new_task(org, label_ids=[a])
    other = await new_task(org, label_ids=[b])
    assert (await org.owner.http.delete(f"{path}/{a}")).status_code == 204
    assert [(await now(org, t))["version"] for t in (both, one, other)] == [2, 2, 1]
    for task, left in ((both, ["Bb"]), (one, [])):
        [(before, after)] = [(x, y) for f, x, y in await past(org, task) if f == "label_ids"]
        assert "Aa" in [x["name"] for x in before]
        assert [x["name"] for x in after] == left


async def test_two_tasks_never_share_a_place(world: World) -> None:
    org = await world.org("Places")
    last = await new_task(org, title="Last")
    await _delete(org, last)
    await new_task(org, title="New")
    await org.owner.http.post(f"{org.path}/tasks/{last['id']}/restore")
    ranks = [t["rank"] for t in await listed(org)]
    assert len(ranks) == len(set(ranks))
    assert [t["title"] for t in await listed(org)][-2:] == ["Last", "New"]


async def test_many_labels_on_one_task(world: World) -> None:
    org = await world.org("Too many")
    path = f"{org.path}/projects/{org.project['id']}/labels"
    ids = [
        (await org.owner.http.post(path, json={"name": f"L{i}"})).json()["id"] for i in range(52)
    ]
    full, empty = await new_task(org, title="Full", label_ids=ids[:50]), await new_task(org)
    done = await bulk(org, "edit", [full, empty], values={"add_label_ids": ids[50:]})
    assert (done["tasks"], why(done)) == (1, {"Full": "too_many_labels"})


# --- imports ----------------------------------------------------------------


async def test_many_labels_on_many_tasks_can_be_saved(world: World) -> None:
    org = await world.org("Wide import")
    names = ", ".join(f"Label {i}" for i in range(35))
    raw = sheet(("Title", "Labels"), *((f"T{i}", names) for i in range(5000)))
    here = {"project_id": org.project["id"]}
    seen = await check(org, raw, **here)
    assert seen["troubles"] == []
    await bring_in(org, raw, seen["plan"], **here)
    assert len((await listed(org))[-1]["label_ids"]) == 35


async def test_a_preview_does_not_tell_of_hidden_projects(world: World) -> None:
    org = await world.org("Hidden codes")
    r = await org.owner.http.post(
        f"{org.path}/projects", json={"name": "Quiet deal", "code": "ACQU"}
    )
    assert r.status_code == 201
    raw = sheet(("Title", "Project"), ("Buy", "Acquisition"), ("Pet", "Zebra"))
    seen = await check(org, raw, org.member)
    assert [p["code"] for p in seen["projects"]] == [None, None]
    assert "ACQU" not in str(seen["projects"])
    # And saving finds a free one
    done = await bring_in(org, raw, seen["plan"], org.member)
    assert len(done["projects"]) == 2


async def test_names_are_matched_like_the_database_does(world: World) -> None:
    org = await world.org("Letters")
    for name, code in (("Hauptstraße", "HS"), ("İstanbul", "IS")):
        r = await org.owner.http.post(f"{org.path}/projects", json={"name": name, "code": code})
        assert r.status_code == 201
    raw = sheet(("Title", "Project"), ("A", "Hauptstraße"), ("B", "HAUPTSTRAßE"), ("C", "İstanbul"))
    seen = await check(org, raw)
    assert [(p["code"], p["tasks"]) for p in seen["projects"]] == [("HS", 2), ("IS", 1)]
    raw = sheet(("Title", "Labels"), ("A", "İzmir, Straße"), ("B", "izmir, STRASSE"))
    here = {"project_id": org.project["id"]}
    seen = await check(org, raw, **here)
    assert seen["projects"][0]["new_labels"] == ["İzmir", "Straße"]
    await bring_in(org, raw, seen["plan"], **here)


@pytest.mark.parametrize(
    ("cell", "seconds"),
    [
        ("1h", 3600), ("2 hrs 30 mins", 9000), ("1 hour", 3600), ("90m", 5400), ("1H30M", 5400),
        ("3 minutes", 180), ("1 month", None), ("1 mo", None), ("2 half days", None),
    ],
)  # fmt: skip
def test_estimates(cell: str, seconds: int | None) -> None:
    assert cells.seconds(cell) == seconds


@pytest.mark.parametrize(
    ("cell", "right"),
    [
        ("2026-05-01", True), ("2026-05-01T09:30:00Z", True), ("2026-05-01 9:30 PM", True),
        ("2026-05-01T09:30:00.000+02:00", True), ("2026-05-01 or 2026-06-01", False),
        ("2026-05-01 later", False),
    ],
)  # fmt: skip
def test_a_date_and_nothing_else(cell: str, right: bool) -> None:
    assert (cells.day(cell, "day_first") is not None) == right


async def test_cells_that_say_too_much(world: World) -> None:
    org = await world.org("Too much")
    who = await world.join(org, project_role="contributor")
    await add_field(org, "Reviewer", "person")
    here = {"project_id": org.project["id"]}
    raw = sheet(("Title", "Reviewer"), ("A", f"{who.email}, {org.owner.email}"))
    seen = await check(org, raw, **here)
    assert [t["says"] for t in seen["troubles"]] == ["Reviewer takes one person"]
    columns: list[dict[str, Any]] = [{"to": "title"}, {"to": "field", "field": "a\0b"}]
    raw = sheet(("Title", "Other"), ("A", "x"))
    await check(org, raw, status=422, columns=columns, **here)
    columns[1]["field"] = " "
    seen = await check(org, raw, columns=columns)
    assert "A column that becomes a field needs a name" in [t["says"] for t in seen["troubles"]]


async def test_a_team_can_still_be_on_projects(world: World) -> None:
    """The way that administrators may use stays open: a project that all may see."""
    org = await world.org("Open team")
    admin = await world.join(org, "administrator")
    project = (await org.owner.http.get(f"{org.path}/projects/{org.project['id']}")).json()
    r = await org.owner.http.patch(
        f"{org.path}/projects/{org.project['id']}", json={"visibility": "organization"},
        headers={"If-Match": f'"{project["version"]}"'},
    )  # fmt: skip
    assert r.status_code == 200, r.text
    assert (await put(org, org.owner, org.team["id"], "contributor", "team")).status_code == 201
    r = await admin.http.patch(
        f"{org.path}/teams/{org.team['id']}",
        json={"member_ids": [*org.team["member_ids"], str(admin.id)]},
        headers={"If-Match": '"1"'},
    )
    assert r.status_code == 200, r.text
