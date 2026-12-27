"""What someone inside could do with bad timing, odd input or a way around. Each of these worked
once, in a review."""

import asyncio
import base64
import csv
import io
import time
import zipfile
from collections.abc import Awaitable
from typing import Any
from uuid import uuid7

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from core.kit.authz import Grant
from core.kit.db import Database
from core.kit.events import Relay
from core.realtime import RealtimeFeed
from core.work import members
from tests.test_bulk import project_of
from tests.test_teams import catch_up, on_project, put, status
from tests.test_work import new_task
from tests.world import Org, World


def picked(*tasks: dict[str, Any]) -> dict[str, Any]:
    return {"tasks": [{"id": t["id"], "version": t["version"]} for t in tasks]}


async def slowest(world: World, work: Awaitable[Any]) -> tuple[Any, float]:
    """The answer, and the longest that somebody else had to wait meanwhile."""
    worst, over = 0.0, False

    async def others() -> None:
        nonlocal worst
        async with world.browser() as http:
            while not over:
                start = time.perf_counter()
                await http.get("/health")
                worst = max(worst, time.perf_counter() - start)
                await asyncio.sleep(0.01)

    beside = asyncio.create_task(others())
    await asyncio.sleep(0.05)
    answer = await work
    over = True
    await beside
    return answer, worst


@pytest.mark.parametrize(
    ("head", "cell"),
    [
        ("Estimate", "1" * 100_000 + "x"), ("Notes", "<" + "@" * 100_000),
        ("Notes", "<" * 100_000 + "@"), ("Notes", "a" + "\n" * 100_000 + "a"),
        ("Due", "1" * 100_000), ("Cost", "1," * 50_000),
        ("Labels", ",".join(map(str, range(20_000)))),
        ("Owner", ",".join(f"{i}@x.test" for i in range(9_000))),
    ],
)  # fmt: skip
async def test_a_hostile_file_holds_nobody_up(world: World, head: str, cell: str) -> None:
    org = await world.org("Hostile")
    body = {"csv": f'Title,{head}\nx,"{cell}"\n', "project_id": org.project["id"]}
    if head == "Cost":
        await org.owner.http.post(
            f"{org.path}/projects/{org.project['id']}/fields",
            json={"name": "Cost", "kind": "money", "currency": "EUR"},
        )
    r, worst = await slowest(world, org.owner.http.post(f"{org.path}/imports/check", json=body))
    assert r.status_code == 200, r.text
    assert worst < 1


async def test_a_hostile_description_leaves_the_export_whole(world: World) -> None:
    org = await world.org("Hostile export")
    text = {"type": "text", "text": "a" + "\n" * 49_000 + "=a"}
    doc = {"type": "doc", "content": [{"type": "paragraph", "content": [text]}]}
    await new_task(org, description=doc)
    path = f"{org.path}/projects/{org.project['id']}/export"
    r, worst = await slowest(world, org.owner.http.post(path))
    assert r.status_code == 200
    assert worst < 1


async def test_an_old_state_never_arrives_last(
    world: World, relay_engine: AsyncEngine, db: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Somebody is added, and telling the engine takes long. Meanwhile somebody else is removed."""
    org = await world.org("Late")
    leaver, other = await world.join(org, project_role="viewer"), await world.join(org)
    real, waiting, first = world.run.authz.replace_grants, asyncio.Event(), True

    async def slow(obj: str, wanted: list[Grant], **kw: Any) -> None:
        nonlocal first
        if first:
            first = False
            waiting.set()
            await asyncio.sleep(0.5)
        await real(obj, wanted, **kw)

    monkeypatch.setattr(world.run.authz, "replace_grants", slow)
    adding = asyncio.create_task(put(org, org.owner, other.id, "viewer"))
    await waiting.wait()
    path = f"{org.path}/projects/{org.project['id']}/members/{leaver.id}"
    assert (await org.owner.http.delete(path)).status_code == 204
    assert await status(org, leaver) == 404
    assert (await adding).status_code == 201
    await catch_up(world, relay_engine, db)
    assert str(leaver.id) not in await on_project(org)
    assert (await status(org, leaver), await status(org, other)) == (404, 200)


async def test_a_team_is_no_way_into_a_private_project(world: World) -> None:
    org = await world.org("Side door")
    admin = await world.join(org, "administrator")
    path = f"{org.path}/teams/{org.team['id']}"

    async def join() -> int:
        now = next(
            t for t in (await admin.http.get(f"{org.path}/teams")).json()
            if t["id"] == org.team["id"]
        )  # fmt: skip
        r = await admin.http.patch(
            path, json={"member_ids": [*now["member_ids"], str(admin.id)]},
            headers={"If-Match": f'"{now["version"]}"'},
        )  # fmt: skip
        return r.status_code

    assert (await put(org, org.owner, org.team["id"], "manager", "team")).status_code == 201
    assert await join() == 409
    assert await status(org, admin) == 404
    # In the open, it is fine
    r = await admin.http.post(f"{org.path}/projects/{org.project['id']}/take-access")
    assert r.status_code == 204
    assert await join() == 200


async def moved_out(org: Org) -> tuple[dict[str, Any], dict[str, Any]]:
    """A subtask that left a private project for one that all may see."""
    r = await org.owner.http.post(
        f"{org.path}/projects", json={"name": "Open", "code": "PUB", "visibility": "organization"}
    )
    parent = await new_task(org, title="Secret purchase")
    task = await new_task(org, title="Child")
    r2 = await org.owner.http.patch(
        f"{org.path}/tasks/{task['id']}", json={"parent_id": parent["id"]},
        headers={"If-Match": '"1"'},
    )  # fmt: skip
    task = r2.json()
    r2 = await org.owner.http.post(
        f"{org.path}/projects/{org.project['id']}/bulk-move",
        json=picked(task) | {"to_project_id": r.json()["id"]},
    )
    assert r2.json()["tasks"] == 1, r2.text
    return task, r.json()


async def test_a_moved_task_does_not_tell_where_it_was(world: World) -> None:
    org = await world.org("Moved out")
    task, _ = await moved_out(org)
    assert await status(org, org.member) == 404
    path = f"{org.path}/tasks/{task['id']}/history"
    r = await org.member.http.get(path)
    assert r.status_code == 200
    assert not {w for w in ("Secret", '"WEB"', org.project["id"]) if w in r.text}
    assert [(c["field"], c["hidden"], c["before"]) for c in r.json()["items"]] == [
        ("project_id", False, None), ("parent_id", True, None), ("created", True, None),
    ]  # fmt: skip
    r = await org.owner.http.get(path)
    assert {w for w in ("Secret", '"WEB"') if w in r.text} == {"Secret", '"WEB"'}


async def test_an_export_names_the_right_tasks_after_a_move(world: World) -> None:
    org = await world.org("Moved and exported")
    await moved_out(org)
    r = await org.owner.http.post(f"{org.path}/projects/{org.project['id']}/export")
    raw = zipfile.ZipFile(io.BytesIO(r.content)).read("history.csv").decode()
    tasks = [row[2] for row in csv.reader(io.StringIO(raw))][1:]
    # The child is WEB-3 no longer, and PUB-1 is not WEB-1
    assert sorted(set(tasks)) == ["", "WEB-1", "WEB-2"]
    assert tasks.count("WEB-1") == 1


async def test_someone_off_the_project_hears_no_more_than_that_something_changed(
    world: World, relay_engine: AsyncEngine, db: Database
) -> None:
    org = await world.org("Overheard")
    who = await world.join(org, project_role="contributor")
    task = await new_task(org, owner_id=str(who.id))
    path = f"{org.path}/projects/{org.project['id']}/members/{who.id}"
    assert (await org.owner.http.delete(path)).status_code == 204
    await org.owner.http.patch(
        f"{org.path}/tasks/{task['id']}", json={"title": "Secret"}, headers={"If-Match": '"1"'}
    )
    while await Relay(relay_engine).run_once():
        pass
    sent: list[str] = []

    class Bus:
        async def publish(self, channel: str, message: str) -> None:
            if channel == f"mine:{org.id}:{who.id}":
                sent.append(message)

    feed = RealtimeFeed(relay_engine, db)
    feed.bus = Bus()  # type: ignore[assignment]
    # It first goes through the events of every test before this one
    async with asyncio.timeout(60):
        while await feed.run_once():
            pass
    assert sent
    for secret in (task["id"], str(org.owner.id), "title", org.project["id"]):
        assert not [m for m in sent if secret in m]


async def test_a_live_message_that_failed_is_let_go_after_a_day(
    db: Database, relay_engine: AsyncEngine
) -> None:
    while await Relay(relay_engine).run_once():
        pass
    feed = RealtimeFeed(relay_engine, db)

    class Bus:
        async def publish(self, channel: str, message: str) -> None:
            raise AssertionError("an old message must not be sent again")

    feed.bus = Bus()  # type: ignore[assignment]
    old, new = uuid7(), uuid7()
    async with relay_engine.begin() as conn:
        for event, age in ((old, "25 hours"), (new, "1 hour")):
            await conn.execute(
                text(
                    "INSERT INTO events.held (reader, event_id, envelope, error, held_at)"
                    " VALUES (:r, :e, '{}', 'not sent', now() - CAST(:age AS interval))"
                ),
                {"r": feed.name, "e": event, "age": age},
            )
    assert await feed.retry() == 0
    async with relay_engine.connect() as conn:
        rows = await conn.execute(
            text(
                "SELECT event_id FROM events.held WHERE event_id = ANY(:e) AND replayed_at IS NULL"
            ),
            {"e": [old, new]},
        )
        assert [r.event_id for r in rows] == [new]


async def test_a_conflict_does_not_show_a_task_that_just_left(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    org = await world.org("Left meanwhile")
    who = await world.join(org, project_role="contributor")
    task = await new_task(org, owner_id=str(who.id))
    closed = await project_of(org, "Closed")
    real, moved = members.staff_of, False

    async def slowly(run: Any, org_id: Any, project_id: Any) -> Any:
        nonlocal moved
        staff = await real(run, org_id, project_id)
        if not moved:
            moved = True
            r = await org.owner.http.post(
                f"{org.path}/projects/{org.project['id']}/bulk-move",
                json=picked(task) | {"to_project_id": closed["id"]},
            )
            assert r.json()["tasks"] == 1, r.text
        return staff

    monkeypatch.setattr(members, "staff_of", slowly)
    r = await who.http.patch(
        f"{org.path}/tasks/{task['id']}", json={"estimate_secs": 60}, headers={"If-Match": '"1"'}
    )
    assert r.status_code == 404
    assert closed["id"] not in r.text


async def test_odd_input_is_refused_not_a_crash(world: World) -> None:
    org = await world.org("Odd")
    for raw in (f'["2026-01-01",99999,"{uuid7()}"]', f'["2026-01-01",1e999,"{uuid7()}"]'):
        cursor = base64.urlsafe_b64encode(raw.encode()).decode().rstrip("=")
        r = await org.owner.http.get(f"{org.path}/my-work", params={"cursor": cursor})
        assert r.json()["code"] == "invalid_cursor"
    r = await org.owner.http.patch(
        f"{org.path}/tasks/{org.task['id']}", json={"title": "x"},
        headers={"If-Match": f'"{"9" * 5000}"'},
    )  # fmt: skip
    assert r.json()["code"] == "invalid_version"


async def test_two_labels_that_become_one(world: World) -> None:
    org = await world.org("Labels")
    to = await project_of(org, "Other")
    ids = []
    for project, name in ((org.project, "Straße"), (org.project, "Strasse"), (to, "strasse")):
        r = await org.owner.http.post(
            f"{org.path}/projects/{project['id']}/labels", json={"name": name}
        )
        ids.append(r.json()["id"])
    task = await new_task(org, label_ids=ids[:2])
    r = await org.owner.http.post(
        f"{org.path}/projects/{org.project['id']}/bulk-move",
        json=picked(task) | {"to_project_id": to["id"]},
    )
    assert r.json()["tasks"] == 1, r.text
    r = await org.owner.http.get(f"{org.path}/tasks/{task['id']}")
    assert r.json()["label_ids"] == [ids[2]]


async def test_many_copies_leave_room_for_others(world: World) -> None:
    org = await world.org("Copies")
    who = await world.join(org, project_role="contributor")
    path = f"{org.path}/projects/{org.project['id']}/bulk-copy"
    tasks = [await new_task(org, title=f"T{i}") for i in range(50)]
    for _ in range(2):
        body = picked(*tasks) | {"to_project_id": org.project["id"]}
        r = await who.http.post(path, json=body)
        assert r.status_code == 200, r.text
        r = await who.http.get(
            f"{org.path}/tasks", params={"project_id": org.project["id"], "limit": 200}
        )
        tasks = r.json()["items"][:200]
    body = picked(*tasks) | {"to_project_id": org.project["id"]}
    copies = [asyncio.create_task(who.http.post(path, json=body)) for _ in range(4)]
    await asyncio.sleep(0.1)
    start = time.perf_counter()
    r = await org.owner.http.post(
        f"{org.path}/tasks", json={"project_id": org.project["id"], "title": "Mine"}
    )
    assert r.status_code == 201, r.text
    assert time.perf_counter() - start < 3
    assert {r.status_code for r in await asyncio.gather(*copies)} == {200}
    # And nobody can go on like that
    codes = [(await who.http.post(path, json={})).status_code for _ in range(60)]
    assert codes[-1] == 429
