"""COL-1, 2, 3, 5: comments with their history, naming people, who reads them, and the activity."""

from typing import Any

from sqlalchemy.ext.asyncio import AsyncEngine

from core.collaboration.activity import ActivityFeed
from core.kit.db import Database, Module
from core.kit.events import Relay
from tests.test_work import change, new_task
from tests.world import Org, Person, World, audited, said


async def say(org: Org, who: Person, body: Any, want: int = 201, **more: Any) -> Any:
    if not more:
        more = {"task_id": org.task["id"]}
    r = await who.http.post(f"{org.path}/comments", json={"body": body} | more)
    assert r.status_code == want, r.text
    return r.json()


async def threads(org: Org, who: Person, want: int = 200, **where: Any) -> Any:
    r = await who.http.get(f"{org.path}/comments", params=where or {"task_id": org.task["id"]})
    assert r.status_code == want, r.text
    return r.json()


async def rewrite(org: Org, who: Person, comment: Any, body: Any, want: int = 200) -> Any:
    r = await who.http.patch(
        f"{org.path}/comments/{comment['id']}", json={"body": body},
        headers={"If-Match": f'"{comment["version"]}"'},
    )  # fmt: skip
    assert r.status_code == want, r.text
    return r.json()


async def drop(org: Org, who: Person, comment: Any) -> int:
    return (await who.http.delete(f"{org.path}/comments/{comment['id']}")).status_code


async def feed(world: World, db: Database, relay_engine: AsyncEngine) -> None:
    while await Relay(relay_engine).run_once():
        pass
    reader = ActivityFeed(relay_engine, db)
    reader.runtime = world.run
    while await reader.run_once():
        pass


async def activity(org: Org, who: Person, **where: Any) -> Any:
    r = await who.http.get(f"{org.path}/projects/{org.project['id']}/activity", params=where)
    assert r.status_code == 200, r.text
    return r.json()


async def test_a_thread(world: World) -> None:
    org = await world.org("Thread")
    ann = await world.join(org, project_role="contributor")
    first = (await say(org, ann, said("Which paint?")))["comment"]
    assert (first["author"], first["audience"], first["may_edit"]) == ("contributor", "internal", 1)
    reply = (await say(org, org.owner, said("Matte"), reply_to=first["id"]))["comment"]
    assert (reply["reply_to"], reply["about_id"]) == (first["id"], org.task["id"])
    await say(org, ann, said("No deeper"), 422, reply_to=reply["id"])
    found = (await threads(org, ann))["items"]
    # The newest thread first. The owner's own words come with every sample organization
    assert [t["id"] for t in found] == [first["id"], org.comment["id"]]
    assert [r["id"] for r in found[0]["replies"]] == [reply["id"]]
    assert not found[1]["may_delete"]
    # About the project as a whole
    whole = {"project_id": org.project["id"]}
    await say(org, ann, said("Kick-off went well"), **whole)
    assert len((await threads(org, ann, **whole))["items"]) == 1
    page = await threads(org, ann, task_id=org.task["id"], limit=1)
    rest = await threads(org, ann, task_id=org.task["id"], limit=1, cursor=page["next_cursor"])
    assert (rest["items"][0]["id"], rest["next_cursor"]) == (org.comment["id"], None)


async def test_what_cannot_be_said(world: World) -> None:
    org = await world.org("Unsaid")
    empty = {"type": "doc", "content": [{"type": "paragraph"}]}
    await say(org, org.owner, empty, 422)
    await say(org, org.owner, said("Both"), 422, task_id=org.task["id"],
              project_id=org.project["id"])  # fmt: skip
    await say(org, org.owner, said("Mixed"), 422, reply_to=org.comment["id"], audience="client")
    await say(org, org.owner, said("Hello ", world.b.owner), 422)
    await say(org, org.owner, said("Theirs"), 404, reply_to=world.b.comment["id"])
    script = {"type": "doc", "content": [{"type": "script"}]}
    await say(org, org.owner, script, 422)
    r = await org.owner.http.post(f"{org.path}/projects/{org.project['id']}/archive")
    assert r.status_code in (200, 204)
    await say(org, org.owner, said("Late"), 409)
    [kept] = (await threads(org, org.owner))["items"]
    assert not kept["may_edit"]
    assert not kept["may_delete"]


async def test_editing_keeps_what_was_said(world: World) -> None:
    org = await world.org("Edit")
    was = org.comment
    now = (await rewrite(org, org.owner, was, said("Better words")))["comment"]
    assert (now["version"], now["edited_at"] is not None) == (2, True)
    late = await rewrite(org, org.owner, was, said("Too late"), 412)
    assert late["current"]["body"] == said("Better words")
    r = await org.viewer.http.get(f"{org.path}/comments/{was['id']}/versions")
    assert [v["body"] for v in r.json()["items"]] == [was["body"]]


async def test_deleting_takes_the_words(world: World, db: Database) -> None:
    org = await world.org("Delete")
    ann = await world.join(org, project_role="contributor")
    root = (await say(org, ann, said("Oops")))["comment"]
    root = (await rewrite(org, ann, root, said("Oops again")))["comment"]
    reply = (await say(org, org.owner, said("What?"), reply_to=root["id"]))["comment"]
    assert await drop(org, ann, reply) == 403
    assert await drop(org, ann, root) == 204
    assert await drop(org, ann, root) == 404
    gone = (await threads(org, ann))["items"][0]
    assert (gone["id"], gone["body"], len(gone["replies"])) == (root["id"], None, 1)
    await say(org, ann, said("Still?"), 404, reply_to=root["id"])
    assert (await ann.http.get(f"{org.path}/comments/{root['id']}/versions")).status_code == 404
    async with db.transaction(Module.COLLABORATION, org_id=org.id) as tx:
        assert await tx.value("SELECT count(*) FROM collaboration.comment_version") == 0
    # The mark goes with the last reply
    assert await drop(org, org.owner, reply) == 204
    assert root["id"] not in {t["id"] for t in (await threads(org, ann))["items"]}
    # Taking away someone else's words is on record
    other = (await say(org, ann, said("Rude")))["comment"]
    assert await drop(org, org.owner, other) == 204
    assert [a for a, _ in await audited(world, org)].count("comment.removed") == 1


async def test_naming_someone_gives_no_access(world: World) -> None:
    org = await world.org("Name")
    client = await world.join(org, "guest", project_role="client")
    made = await say(org, org.owner, said("Ask ", org.member, " and ", org.viewer))
    assert [n["id"] for n in made["comment"]["named"]] == [str(org.member.id), str(org.viewer.id)]
    assert [n["id"] for n in made["cannot_see"]] == [str(org.member.id)]
    await threads(org, org.member, 404)
    # A team counts as lacking when any of it does
    team = await say(org, org.owner, said("All of ", org.team))
    assert [n["name"] for n in team["cannot_see"]] == ["Design"]
    # A client is on the project, but does not read what is internal
    inside = await say(org, org.owner, said("Mind ", client))
    assert len(inside["cannot_see"]) == 1
    shared = await say(org, org.owner, said("Dear ", client), task_id=org.task["id"],
                       audience="client")  # fmt: skip
    assert shared["cannot_see"] == []
    await threads(org, client, 404)


async def test_who_is_told(world: World, relay_engine: AsyncEngine) -> None:
    org = await world.org("Told")
    ann = await world.join(org, project_role="contributor")
    made = (await say(org, org.owner, said(org.owner, org.viewer, org.member)))["comment"]
    await rewrite(org, org.owner, made, said(org.viewer, ann))
    while await Relay(relay_engine).run_once():
        pass
    from sqlalchemy import text

    async with relay_engine.connect() as conn:
        rows = await conn.execute(
            text("SELECT envelope FROM events.event_log WHERE org_id = :o"
                 " AND topic = 'collab.events' ORDER BY position"), {"o": org.id},
        )  # fmt: skip
        told = [r.envelope["data"]["mentioned"] for r in rows]
    # The sample comment, then only those who can read it, then only the new one
    assert told == [[], [str(org.viewer.id)], [str(ann.id)]]


async def test_activity(world: World, db: Database, relay_engine: AsyncEngine) -> None:
    org = await world.org("Activity")
    ann = await world.join(org, project_role="contributor")
    await say(org, ann, said("Hidden words"))
    r = await change(org, org.owner, org.task, 1, title="Renamed")
    assert r.status_code == 200, r.text
    await feed(world, db, relay_engine)
    newest = (await activity(org, org.viewer))["items"]
    assert (newest[0]["kind"], newest[0]["title"], newest[0]["changed"]) == (
        "work.task.changed", "Renamed", ["title"],
    )  # fmt: skip
    assert (newest[1]["kind"], newest[1]["actor"]) == ("collab.comment.added", "contributor")
    assert "Hidden words" not in str(newest)
    by_ann = (await activity(org, org.viewer, user_id=str(ann.id)))["items"]
    assert {h["actor_id"] for h in by_ann} == {str(ann.id)}
    talk = (await activity(org, org.viewer, topic="comments"))["items"]
    assert {h["topic"] for h in talk} == {"comments"}
    assert len(talk) == 2
    page, seen = await activity(org, org.viewer, limit=2), []
    while True:
        seen += [h["id"] for h in page["items"]]
        if not page["next_cursor"]:
            break
        page = await activity(org, org.viewer, limit=2, cursor=page["next_cursor"])
    everything = (await activity(org, org.viewer, limit=200))["items"]
    assert seen == [h["id"] for h in everything]


async def test_comments_follow_a_task_that_moves(
    world: World, db: Database, relay_engine: AsyncEngine
) -> None:
    org = await world.org("Follow")
    r = await org.owner.http.post(f"{org.path}/projects", json={"name": "Next", "code": "NXT"})
    there = r.json()
    task = await new_task(org, title="Moving")
    await say(org, org.owner, said("Take me along"), task_id=task["id"])
    r = await org.owner.http.post(
        f"{org.path}/projects/{org.project['id']}/bulk-move",
        json={"tasks": [{"id": task["id"], "version": 1}], "to_project_id": there["id"]},
    )
    assert r.status_code == 200, r.text
    # At once, for whoever is on the new project, and no longer for the old one
    assert len((await threads(org, org.owner, task_id=task["id"]))["items"]) == 1
    await threads(org, org.viewer, 404, task_id=task["id"])
    await feed(world, db, relay_engine)
    async with db.transaction(Module.COLLABORATION, org_id=org.id) as tx:
        assert (
            str(
                await tx.value(
                    "SELECT project_id FROM collaboration.comment WHERE about_id = :t", t=task["id"]
                )
            )
            == there["id"]
        )
    old = (await activity(org, org.viewer))["items"]
    assert "Moving" not in str(old)
