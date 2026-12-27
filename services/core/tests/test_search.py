"""SRC-1: finding projects, tasks and comments by their words, and only what the asker may open."""

from typing import Any

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine

from core.kit.db import Database
from core.kit.search import LENGTH, excerpt
from tests.test_comments import feed
from tests.test_work import change, new_task
from tests.world import Org, Person, World, said


async def search(who: Person, org: Org, what: str, q: str, **params: Any) -> list[dict[str, Any]]:
    r = await who.http.get(f"{org.path}/search/{what}", params={"q": q, **params})
    assert r.status_code == 200, r.text
    return list(r.json()["items"])


async def titles(who: Person, org: Org, q: str) -> list[str]:
    return [t["title"] for t in await search(who, org, "tasks", q)]


async def comment(who: Person, org: Org, text: str, **about: Any) -> dict[str, Any]:
    r = await who.http.post(f"{org.path}/comments", json={"body": said(text), **about})
    assert r.status_code == 201, r.text
    return dict(r.json()["comment"])


async def test_words_of_a_task(world: World) -> None:
    org = await world.org("Words")
    me = org.owner
    await new_task(org, title="Crème brûlée, für Frau Müller")
    await new_task(org, title="Плакат для выставки")
    await new_task(org, title="Move assets/logo-final_v2.png")
    # Any case, without accents, and the last word unfinished
    for q in ("creme BRU", "müll", "MULLER creme", "frau"):
        assert await titles(me, org, q) == ["Crème brûlée, für Frau Müller"], q
    assert await titles(me, org, "плак") == ["Плакат для выставки"]
    for q in ("logo", "final v2", "logo-fin", "assets/logo"):
        assert await titles(me, org, q) == ["Move assets/logo-final_v2.png"], q
    # Only the last may be unfinished, and all have to be there
    assert await titles(me, org, "bru creme") == []
    assert await titles(me, org, "creme cake") == []
    # What means something in a query of the database is just text here
    for q in ("creme & !frau", "creme | cake", "'creme'", "creme:*", "\\creme", "<-> creme"):
        assert await titles(me, org, q) in ([], ["Crème brûlée, für Frau Müller"]), q


async def test_titles_come_before_descriptions(world: World) -> None:
    org = await world.org("Order")
    first = await new_task(org, title="Poster one")
    text = "Long before. " * 30 + "It goes with the poster on the wall. " + "Long after. " * 30
    inside = await new_task(org, title="Something", description=said(text))
    last = await new_task(org, title="Poster two")
    found = await search(org.owner, org, "tasks", "poster")
    assert [t["id"] for t in found] == [last["id"], first["id"], inside["id"]]
    assert found[0]["excerpt"] is None
    assert "goes with the poster on" in found[2]["excerpt"]
    assert found[2]["excerpt"].startswith("… ")
    assert found[2]["excerpt"].endswith(" …")
    # The names of formats are not words of it
    assert await titles(org.owner, org, "paragraph") == []
    # By the number, as people write it
    code = f"{org.project['code']}-{inside['number']}".lower()
    assert [t["id"] for t in await search(org.owner, org, "tasks", code)] == [inside["id"]]
    # Page by page, each once
    seen, cursor = [], None
    for _ in range(3):
        r = await org.owner.http.get(
            f"{org.path}/search/tasks",
            params={"q": "poster", "limit": 1} | ({"cursor": cursor} if cursor else {}),
        )
        seen += [t["id"] for t in r.json()["items"]]
        cursor = r.json()["next_cursor"]
    assert seen == [last["id"], first["id"], inside["id"]]
    assert cursor is None


async def test_it_follows_changes(world: World) -> None:
    org = await world.org("Follows")
    task = await new_task(org, title="Leaflet")
    words = await comment(org.owner, org, "Print it on thick cardboard", task_id=task["id"])
    assert (await change(org, org.owner, task, 1, title="Brochure")).status_code == 200
    assert await titles(org.owner, org, "leaflet") == []
    assert await titles(org.owner, org, "brochure") == ["Brochure"]
    [found] = await search(org.owner, org, "comments", "CARDB")
    assert (found["id"], found["title"], found["number"]) == (words["id"], "Brochure", 2)
    assert found["excerpt"] == "Print it on thick cardboard"
    r = await org.owner.http.patch(
        f"{org.path}/comments/{words['id']}", json={"body": said("On thin paper")},
        headers={"If-Match": '"1"'},
    )  # fmt: skip
    assert r.status_code == 200, r.text
    assert await search(org.owner, org, "comments", "cardboard") == []
    assert len(await search(org.owner, org, "comments", "paper")) == 1
    # What is in the trash is not found, and neither is what was said about it
    r = await org.owner.http.delete(f"{org.path}/tasks/{task['id']}", headers={"If-Match": '"2"'})
    assert r.status_code == 204, r.text
    assert await titles(org.owner, org, "brochure") == []
    assert await search(org.owner, org, "comments", "paper") == []


async def test_only_what_the_asker_can_open(world: World) -> None:
    org = await world.org("Closed")
    outsider, viewer = await world.join(org), await world.join(org, project_role="viewer")
    client = await world.join(org, "guest", project_role="client")
    task = await new_task(org, title="Zebra crossing")
    await comment(org.owner, org, "The zebra is late", task_id=task["id"])
    await comment(org.owner, org, "Zebra for the client", project_id=org.project["id"],
                  audience="client")  # fmt: skip
    r = await org.owner.http.post(
        f"{org.path}/projects",
        json={"name": "Zebra open", "code": "ZEB", "visibility": "organization"},
    )
    assert r.status_code == 201, r.text
    opened = await new_task(org, project_id=r.json()["id"], title="Zebra for all")
    everywhere = {task["id"], opened["id"]}
    for who, tasks, comments in (
        (org.owner, everywhere, 2), (viewer, everywhere, 2), (outsider, {opened["id"]}, 0),
        # Comments meant for clients are read in the portal
        (client, set(), 0),
    ):  # fmt: skip
        assert {t["id"] for t in await search(who, org, "tasks", "zebra")} == tasks
        assert len(await search(who, org, "comments", "zebra")) == comments
    assert await search(client, org, "projects", "zebra") == []
    assert [p["code"] for p in await search(outsider, org, "projects", "zebra")] == ["ZEB"]
    r = await org.owner.http.delete(f"{org.path}/projects/{org.project['id']}/members/{viewer.id}")
    assert r.status_code == 204, r.text
    assert {t["id"] for t in await search(viewer, org, "tasks", "zebra")} == {opened["id"]}
    assert await search(viewer, org, "comments", "zebra") == []


async def test_a_comment_is_not_found_by_what_it_is_made_of(world: World) -> None:
    org = await world.org("Parts")
    body = {
        "type": "doc",
        "content": [{"type": "paragraph", "content": [
            {"type": "text", "text": "Look "},
            {"type": "text", "text": "here",
             "marks": [{"type": "link", "attrs": {"href": "https://secret.test/giraffe"}}]},
        ]}],
    }  # fmt: skip
    r = await org.owner.http.post(
        f"{org.path}/comments", json={"body": body, "project_id": org.project["id"]}
    )
    assert r.status_code == 201, r.text
    assert len(await search(org.owner, org, "comments", "look here")) == 1
    for q in ("giraffe", "paragraph", "text", "link"):
        assert await search(org.owner, org, "comments", q) == [], q


@pytest.mark.parametrize("q", ["", "a", " - ", "x" * 201, "*:"])
async def test_too_little_or_too_much(world: World, q: str) -> None:
    for what in ("projects", "tasks", "comments"):
        r = await world.a.owner.http.get(f"{world.a.path}/search/{what}", params={"q": q})
        assert r.status_code == 422, r.text


async def test_recent_activity_of_my_projects(
    world: World, db: Database, relay_engine: AsyncEngine
) -> None:
    org = await world.org("Recent")
    ann = await world.join(org, project_role="contributor")
    outsider = await world.join(org)
    task = await new_task(org, title="Newest thing")
    await feed(world, db, relay_engine)
    r = await ann.http.get(f"{org.path}/recent-activity")
    assert r.status_code == 200, r.text
    items = r.json()["items"]
    assert {i["project_name"] for i in items} == {org.project["name"]}
    assert (items[0]["about_id"], items[0]["title"]) == (task["id"], "Newest thing")
    r = await outsider.http.get(f"{org.path}/recent-activity")
    assert r.json()["items"] == []


def test_the_excerpt() -> None:
    assert excerpt("A short text", "sho") == "A short text"
    assert excerpt("A short text", "hort") is None
    assert excerpt("Die Straße ist lang", "strasse") == "Die Straße ist lang"
    long = "word " * 100 + "Überraschung " + "tail " * 100
    found = excerpt(long, "uberr")
    assert found is not None
    assert "Überraschung" in found
    assert len(found) <= LENGTH + 4
    assert found.startswith("… word")
    assert found.endswith("tail …")
    # No spaces to cut at
    assert excerpt("q" * 1000, "qq") == "q" * LENGTH + " …"
