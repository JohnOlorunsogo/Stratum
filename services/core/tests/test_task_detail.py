"""TSK-1, 2 and 3: descriptions, contributors, labels and subtasks."""

import asyncio
import json
from typing import Any
from uuid import uuid7

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine

from core.kit.events import Relay
from core.work.rich_text import clean
from tests.test_work import change, new_task
from tests.world import Org, Person, World


def doc(*blocks: Any) -> dict[str, Any]:
    return {"type": "doc", "content": list(blocks)}


def para(*inline: Any) -> dict[str, Any]:
    return {"type": "paragraph", "content": list(inline)}


def words(text: str, *marks: dict[str, Any]) -> dict[str, Any]:
    return {"type": "text", "text": text} | ({"marks": list(marks)} if marks else {})


def link(href: Any) -> dict[str, Any]:
    return doc(para(words("here", {"type": "link", "attrs": {"href": href}})))


async def read(org: Org, task: dict[str, Any]) -> dict[str, Any]:
    r = await org.owner.http.get(f"{org.path}/tasks/{task['id']}")
    assert r.status_code == 200
    return dict(r.json())


async def label(org: Org, name: str, who: Person | None = None) -> Any:
    path = f"{org.path}/projects/{org.project['id']}/labels"
    return await (who or org.owner).http.post(path, json={"name": name})


# --- rich text --------------------------------------------------------------

GOOD = doc(
    {"type": "heading", "attrs": {"level": 2}, "content": [words("Aim")]},
    para(words("Bold", {"type": "bold"}), {"type": "hardBreak"}, words("x", {"type": "code"})),
    {
        "type": "orderedList",
        "attrs": {"start": 3},
        "content": [{"type": "listItem", "content": [para(words("Third"))]}],
    },
    {"type": "blockquote", "content": [para(words("Said"))]},
    {"type": "codeBlock", "content": [words("<script>alert(1)</script>")]},
    {"type": "horizontalRule"},
)


def test_known_parts_stay_as_they_are() -> None:
    assert clean(GOOD) == GOOD
    for href in ("https://a.test/x?y=1", "http://a.test", "mailto:a@b.test"):
        assert clean(link(href)) == link(href)
    # What an editor adds without a value is left out
    extra = {"type": "orderedList", "attrs": {"start": 1, "type": None}}
    item = {"type": "listItem", "content": [para(words("One"))]}
    made = clean(doc(extra | {"content": [item]}))
    assert made
    assert made["content"][0]["attrs"] == {"start": 1}


def test_nothing_written_is_nothing() -> None:
    assert clean(doc({"type": "paragraph"})) is None
    assert clean(None) is None


def nested(levels: int) -> dict[str, Any]:
    inside = para(words("deep"))
    for _ in range(levels):
        inside = {"type": "blockquote", "content": [inside]}
    return doc(inside)


@pytest.mark.parametrize(
    "bad",
    [
        {"type": "paragraph"},
        {"type": "doc"},
        doc({"type": "image", "attrs": {"src": "https://a.test/x.png"}}),
        doc({"type": "html", "content": [words("x")]}),
        doc(words("loose")),
        doc(para(words(""))),
        doc(para(words("a\0b"))),
        doc(para(words("a\ud800b"))),
        doc(para(words("x", {"type": "textStyle"}))),
        doc(para(words("x", {"type": "bold"}, {"type": "bold"}))),
        doc(para(words("x", {"type": "bold", "attrs": {"onclick": "x"}}))),
        doc(para(words("x") | {"onclick": "x"})),
        doc({"type": "paragraph", "attrs": {"style": "x"}}),
        doc({"type": "heading", "attrs": {"level": 9}}),
        doc({"type": "heading", "attrs": {"level": True}}),
        doc({"type": "heading"}),
        doc({"type": ["paragraph"]}),
        doc({"type": "codeBlock", "content": [words("x", {"type": "bold"})]}),
        link("javascript:alert(1)"),
        link("JaVaScRiPt:alert(1)"),
        link("java\nscript:alert(1)"),
        link(" javascript:alert(1)"),
        link("data:text/html,x"),
        link("//a.test"),
        link("/relative"),
        link("https://"),
        link("http://[bad"),
        link("mailto:nobody"),
        link(None),
        link(["https://a.test"]),
        nested(20),
        nested(400),
        doc(para(words("x" * 50_001))),
        doc(*[{"type": "horizontalRule"}] * 5_001),
    ],
)
async def test_anything_else_is_refused(world: World, bad: dict[str, Any]) -> None:
    with pytest.raises(ValueError, match=r"\w"):
        clean(bad)
    org = world.a
    r = await org.owner.http.post(
        f"{org.path}/tasks",
        # Written by hand, because the test client refuses to send half a character
        content=json.dumps({"project_id": org.project["id"], "title": "Bad", "description": bad}),
        headers={"Content-Type": "application/json"},
    )
    assert r.status_code == 422, r.text


async def test_a_description_is_kept_with_its_history(world: World) -> None:
    org = world.a
    task = await new_task(org, description=GOOD)
    assert (await read(org, task))["description"] == GOOD
    after = doc(para(words("Shorter")))
    r = await change(org, org.owner, task, 1, description=after)
    assert r.json()["description"] == after
    r = await change(org, org.owner, task, 1, description=GOOD)
    assert (r.status_code, r.json()["current"]["description"]) == (412, after)
    r = await change(org, org.owner, task, 2, description=doc({"type": "paragraph"}))
    assert r.json()["description"] is None
    seen = (await org.owner.http.get(f"{org.path}/tasks/{task['id']}/history")).json()["items"]
    assert [(c["before"], c["after"]) for c in seen[:2]] == [(after, None), (GOOD, after)]
    listed = await org.owner.http.get(
        f"{org.path}/tasks", params={"project_id": org.project["id"], "limit": 200}
    )
    assert all("description" not in t for t in listed.json()["items"]), "too much for a list"


async def test_a_character_that_cannot_be_saved_is_refused(world: World) -> None:
    org = world.a
    r = await org.owner.http.post(
        f"{org.path}/tasks", json={"project_id": org.project["id"], "title": "a\0b"}
    )
    assert (r.status_code, r.json()["code"]) == (422, "invalid_character")
    r = await org.owner.http.get(f"{org.path}/projects", params={"q": "a\0b"})
    assert (r.status_code, r.json()["code"]) == (422, "invalid_character")


# --- people -----------------------------------------------------------------


async def test_a_contributor_on_a_task_may_change_it_but_not_whose_it_is(world: World) -> None:
    org = world.a
    helper = await world.join(org, project_role="contributor")
    other = await world.join(org, project_role="contributor")
    task = await new_task(org, contributor_ids=[str(helper.id)])
    assert task["contributor_ids"] == [str(helper.id)]
    assert (await change(org, other, task, 1, title="Mine now")).status_code == 403
    r = await change(org, helper, task, 1, title="Better")
    assert r.status_code == 200, r.text
    for refused in (
        {"owner_id": str(helper.id)},
        {"due_on": "2027-01-01"},
        {"contributor_ids": []},
        {"contributor_ids": [str(helper.id), str(other.id)]},
    ):
        assert (await change(org, helper, task, 2, **refused)).status_code == 403
    # The same people in the same roles is no change
    same = {"contributor_ids": [str(helper.id)], "owner_id": task["owner_id"], "priority": 0}
    assert (await change(org, helper, task, 2, **same)).status_code == 200
    # Taken off, they may only read again
    assert (await change(org, org.owner, task, 3, contributor_ids=[])).status_code == 200
    assert (await change(org, helper, task, 4, title="Still me")).status_code == 403


async def test_who_can_help(world: World) -> None:
    org = world.a
    helper = await world.join(org, project_role="contributor")
    task = await new_task(org)
    for outsider in (org.member, world.b.owner):
        r = await change(org, org.owner, task, 1, contributor_ids=[str(outsider.id)])
        assert (r.status_code, r.json()["code"]) == (422, "contributor_not_on_project")
    r = await change(
        org, org.owner, task, 1, contributor_ids=[str(helper.id), str(helper.id), task["owner_id"]]
    )
    assert r.json()["contributor_ids"] == [str(helper.id)], "the owner is not a helper too"
    r = await change(org, org.owner, task, 2, owner_id=str(helper.id))
    assert (r.json()["owner_id"], r.json()["contributor_ids"]) == (str(helper.id), [])
    r = await helper.http.post(
        f"{org.path}/tasks",
        json={
            "project_id": org.project["id"], "title": "x", "contributor_ids": [str(org.owner.id)]
        },
    )  # fmt: skip
    assert r.status_code == 403, "giving work to others belongs to leads and managers"


# --- labels -----------------------------------------------------------------


async def test_labels(world: World) -> None:
    org = world.a
    contributor = await world.join(org, project_role="contributor")
    assert (await label(org, "Print", contributor)).status_code == 403
    r = await label(org, "Print")
    assert r.status_code == 201, r.text
    print_, web = r.json(), (await label(org, "Web")).json()
    r = await label(org, " print ")
    assert (r.status_code, r.json()["code"]) == (409, "label_taken")

    task = await new_task(org, owner_id=str(contributor.id), label_ids=[print_["id"]])
    r = await change(org, contributor, task, 1, label_ids=[web["id"], print_["id"]])
    assert set(r.json()["label_ids"]) == {web["id"], print_["id"]}
    seen = (await org.owner.http.get(f"{org.path}/tasks/{task['id']}/history")).json()["items"]
    assert (seen[0]["field"], seen[0]["before"]) == ("label_ids", [print_])

    path = f"{org.path}/projects/{org.project['id']}"
    r = await org.owner.http.put(f"{path}/labels/{web['id']}", json={"name": "Site"})
    assert r.json() == {"id": web["id"], "name": "Site"}
    assert (await org.owner.http.delete(f"{path}/labels/{print_['id']}")).status_code == 204
    assert (await read(org, task))["label_ids"] == [web["id"]]
    names = [x["name"] for x in (await org.owner.http.get(path)).json()["labels"]]
    assert "Site" in names
    assert "Print" not in names


async def test_a_label_of_another_project_is_unknown(world: World) -> None:
    org = world.a
    r = await org.owner.http.post(f"{org.path}/projects", json={"name": "Other", "code": "OTH"})
    other = r.json()["id"]
    r = await org.owner.http.post(f"{org.path}/projects/{other}/labels", json={"name": "Secret"})
    theirs = r.json()
    task = await new_task(org)
    r = await change(org, org.owner, task, 1, label_ids=[theirs["id"]])
    assert (r.status_code, r.json()["code"]) == (422, "unknown_label")
    assert "Secret" not in r.text
    r = await org.owner.http.delete(
        f"{org.path}/projects/{org.project['id']}/labels/{theirs['id']}"
    )
    assert r.status_code == 404


async def test_removing_a_label_while_it_is_used(world: World) -> None:
    org = world.a
    path = f"{org.path}/projects/{org.project['id']}/labels"
    for i in range(8):
        made = (await label(org, f"Fleeting {i}")).json()
        task = await new_task(org)
        used, gone = await asyncio.gather(
            change(org, org.owner, task, 1, label_ids=[made["id"]]),
            org.owner.http.delete(f"{path}/{made['id']}"),
        )
        assert gone.status_code == 204
        assert used.status_code in (200, 422), used.text
        assert (await read(org, task))["label_ids"] == []


# --- subtasks ---------------------------------------------------------------


async def test_a_parent_counts_its_children(world: World) -> None:
    org = world.a
    ids = {s["category"]: s["id"] for s in org.project["statuses"]}
    parent = await new_task(org)
    kids = [await new_task(org, parent_id=parent["id"]) for _ in range(3)]
    await new_task(org, parent_id=kids[0]["id"], status_id=ids["done"])
    await change(org, org.owner, kids[0], 1, status_id=ids["done"])
    await change(org, org.owner, kids[1], 1, status_id=ids["cancelled"])
    now = await read(org, parent)
    assert (now["children_done"], now["children"]) == (1, 2), "direct ones, not the cancelled one"
    assert now["version"] == 1


async def test_three_levels_and_no_circles(world: World) -> None:
    org = world.a
    one = await new_task(org)
    two = await new_task(org, parent_id=one["id"])
    three = await new_task(org, parent_id=two["id"])

    async def refused(task: dict[str, Any], parent: str) -> str:
        r = await change(org, org.owner, task, 1, parent_id=parent)
        assert r.status_code == 422, r.text
        return str(r.json()["code"])

    r = await org.owner.http.post(
        f"{org.path}/tasks",
        json={"project_id": org.project["id"], "title": "x", "parent_id": three["id"]},
    )
    assert (r.status_code, r.json()["code"]) == (422, "too_many_levels")
    assert await refused(one, one["id"]) == "parent_inside_task"
    assert await refused(one, three["id"]) == "parent_inside_task"
    top = await new_task(org)
    assert await refused(one, top["id"]) == "too_many_levels", "its subtasks count too"
    assert await refused(one, world.b.task["id"]) == "unknown_parent"
    r = await change(org, org.owner, two, 1, parent_id=None)
    assert (r.status_code, r.json()["parent_id"]) == (200, None)
    r = await change(org, org.owner, one, 1, parent_id=top["id"])
    assert r.json()["parent_id"] == top["id"]
    seen = (await org.owner.http.get(f"{org.path}/tasks/{one['id']}/history")).json()["items"]
    assert (seen[0]["before"], seen[0]["after"]["number"]) == (None, top["number"])


async def test_two_moves_at_once_make_no_circle(world: World) -> None:
    org = world.a
    for _ in range(5):
        a, b = await new_task(org), await new_task(org)
        replies = await asyncio.gather(
            change(org, org.owner, a, 1, parent_id=b["id"]),
            change(org, org.owner, b, 1, parent_id=a["id"]),
        )
        assert sorted(r.status_code for r in replies) == [200, 422]


async def place(
    org: Org, who: Person, task: dict[str, Any], side: str, by: Any, **more: Any
) -> Any:
    now = (await org.owner.http.get(f"{org.path}/tasks/{task['id']}")).json()
    return await who.http.patch(
        f"{org.path}/tasks/{task['id']}",
        json={"place": {"side": side, "task_id": by["id"]}} | more,
        headers={"If-Match": f'"{now["version"]}"'},
    )


async def order(org: Org) -> list[str]:
    r = await org.owner.http.get(f"{org.path}/tasks", params={"project_id": org.project["id"]})
    return [t["title"] for t in r.json()["items"]]


async def test_a_card_goes_where_it_is_put(world: World) -> None:
    org = await world.org("Order")
    a = org.task
    b, c, d = [await new_task(org, title=t) for t in "bcd"]
    owner = org.owner
    assert (await place(org, owner, d, "after", a)).status_code == 200
    assert await order(org) == ["First", "d", "b", "c"]
    assert (await place(org, owner, c, "before", a)).status_code == 200
    assert await order(org) == ["c", "First", "d", "b"]
    # To another column and a place in it, in one change
    done = next(s["id"] for s in org.project["statuses"] if s["category"] == "done")
    r = await place(org, owner, c, "after", b, status_id=done)
    assert (r.json()["status_id"], r.json()["completed_at"] is not None) == (done, True)
    assert await order(org) == ["First", "d", "b", "c"]
    # Many times into the same gap
    for card in (b, c, b, c, d, b):
        assert (await place(org, owner, card, "after", a)).status_code == 200
    assert await order(org) == ["First", "b", "d", "c"]


async def test_two_cards_put_in_one_place_at_once(world: World) -> None:
    org = await world.org("Same gap")
    cards = [await new_task(org, title=str(i)) for i in range(6)]
    first, *others = cards
    done = await asyncio.gather(*(place(org, org.owner, c, "after", first) for c in others))
    assert {r.status_code for r in done} == {200}
    assert len({r.json()["rank"] for r in done}) == len(others)
    assert (await order(org))[:2] == ["First", "0"]


async def test_where_a_card_cannot_go(world: World) -> None:
    org = await world.org("Bad places")
    helper = await world.join(org, project_role="contributor")
    a, b = await new_task(org), await new_task(org, owner_id=str(helper.id))
    for by in (a, world.b.task, {"id": str(uuid7())}):
        r = await place(org, org.owner, a, "after", by)
        assert (r.status_code, r.json()["code"]) == (422, "unknown_neighbour")
    assert (await org.owner.http.delete(f"{org.path}/tasks/{org.task['id']}")).status_code == 204
    r = await place(org, org.owner, a, "after", org.task)
    assert r.json()["code"] == "unknown_neighbour"
    # Their own card, but not someone else's
    assert (await place(org, helper, b, "before", a)).status_code == 200
    assert (await place(org, helper, a, "before", b)).status_code == 403
    r = await org.owner.http.patch(
        f"{org.path}/tasks/{a['id']}", json={"place": None}, headers={"If-Match": '"1"'}
    )
    assert r.status_code == 422


async def test_the_list_says_which_change_it_is_up_to_date_with(
    world: World, relay_engine: AsyncEngine
) -> None:
    org = await world.org("Counted")
    params = {"project_id": org.project["id"]}

    async def seq() -> int:
        return (await org.owner.http.get(f"{org.path}/tasks", params=params)).json()["seq"]

    async def settle() -> None:
        while await Relay(relay_engine).run_once():
            pass

    await settle()
    before = await seq()
    task = await new_task(org)
    await settle()
    assert await seq() == before + 1
    await change(org, org.owner, task, 1, title="Again")
    await settle()
    assert await seq() == before + 2
