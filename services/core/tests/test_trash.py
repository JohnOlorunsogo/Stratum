"""TSK-4, TSK-9 and PRJ-7: statuses, the trash, archiving, and what is removed for good."""

import csv
import io
import json
import zipfile
from datetime import timedelta
from typing import Any
from uuid import UUID, uuid7

import pytest
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.ext.asyncio import create_async_engine

from core.kit.config import settings
from core.kit.db import Module
from core.kit.events import Envelope
from core.work import grants
from core.work.happenings import PROJECT_CHANGED
from core.work.trash import empty
from tests.test_work import change, new_task
from tests.world import Org, Person, World, audited


def at(org: Org, path: str = "") -> str:
    return f"{org.path}/projects/{org.project['id']}{path}"


async def statuses(org: Org) -> dict[str, dict[str, Any]]:
    r = await org.owner.http.get(at(org))
    return {s["name"]: s for s in r.json()["statuses"]}


async def titles(org: Org) -> set[str]:
    r = await org.owner.http.get(f"{org.path}/tasks", params={"project_id": org.project["id"]})
    return {t["title"] for t in r.json()["items"]}


async def history(org: Org, task: dict[str, Any]) -> list[dict[str, Any]]:
    r = await org.owner.http.get(f"{org.path}/tasks/{task['id']}/history")
    return list(r.json()["items"])


async def aged(world: World, org: Org, table: str, record: str, days: float) -> None:
    async with world.run.db.transaction(Module.WORK, org_id=org.id) as tx:
        await tx.run(
            f"UPDATE work.{table} SET deleted_at = deleted_at - CAST(:by AS interval)"
            f" WHERE {'trashed_with' if table == 'task' else 'id'} = :id",
            by=timedelta(days=days), id=UUID(record),
        )  # fmt: skip


async def left(world: World, org: Org, table: str, column: str, value: str) -> int:
    async with world.run.db.transaction(Module.WORK, org_id=org.id) as tx:
        return int(
            await tx.value(
                f"SELECT count(*) FROM work.{table} WHERE org_id = :o AND {column} = :v",
                o=org.id, v=UUID(value),
            )
        )  # fmt: skip


async def empty_all(world: World) -> None:
    relay = create_async_engine(settings().relay_database_url)
    while await empty(relay, world.run.db):
        pass
    await relay.dispose()


# --- statuses ---------------------------------------------------------------


async def test_a_lead_shapes_the_statuses(world: World) -> None:
    org = await world.org("Flow")
    lead = org.owner.http
    new = {"name": "In review", "category": "active"}
    r = await lead.post(at(org, "/statuses"), json=new)
    assert r.status_code == 201, r.text
    review = r.json()
    assert list(await statuses(org)) == [
        "Backlog", "Ready", "In progress", "In review", "Done", "Cancelled",
    ]  # fmt: skip
    r = await lead.post(at(org, "/statuses"), json=new | {"name": "in REVIEW"})
    assert r.json()["code"] == "status_taken"
    r = await lead.put(at(org, f"/statuses/{review['id']}"), json={"name": "Checking"})
    assert r.json() == review | {"name": "Checking"}
    r = await lead.put(at(org, f"/statuses/{review['id']}"), json={"name": "done"})
    assert r.json()["code"] == "status_taken"

    ids = [s["id"] for s in (await statuses(org)).values()]
    r = await lead.put(at(org, "/statuses/order"), json={"ids": ids[::-1]})
    assert [s["id"] for s in r.json()] == ids[::-1]
    assert [s["id"] for s in (await statuses(org)).values()] == ids[::-1]
    for wrong in (ids[1:], [*ids, ids[0]], [*ids[1:], str(uuid7())]):
        r = await lead.put(at(org, "/statuses/order"), json={"ids": wrong})
        assert r.json()["code"] == "statuses_changed"
    # A new task starts in the first open status, though Cancelled and Done now come before it
    task = await new_task(org)
    assert task["status_id"] == review["id"]


async def test_tasks_of_a_removed_status_move(world: World) -> None:
    org = await world.org("Moves")
    now = await statuses(org)
    done = await new_task(org, title="Finished", status_id=now["Done"]["id"])
    binned = await new_task(org, title="Binned", status_id=now["Done"]["id"])
    await org.owner.http.delete(f"{org.path}/tasks/{binned['id']}")
    path = at(org, f"/statuses/{now['Done']['id']}")
    r = await org.owner.http.delete(path)
    assert r.json()["code"] == "last_done_status"
    r = await org.owner.http.post(
        at(org, "/statuses"), json={"name": "Shipped", "category": "done"}
    )
    for nowhere in ({}, {"move_to": now["Done"]["id"]}, {"move_to": str(uuid7())}):
        r = await org.owner.http.delete(path, params=nowhere)
        assert r.json()["code"] == "tasks_need_a_status"
    r = await org.owner.http.delete(path, params={"move_to": now["Ready"]["id"]})
    assert r.status_code == 204, r.text

    r = await org.owner.http.get(f"{org.path}/tasks/{done['id']}")
    after = r.json()
    assert (after["status_id"], after["completed_at"]) == (now["Ready"]["id"], None)
    assert after["version"] == done["version"] + 1
    last = (await history(org, done))[0]
    assert (last["field"], last["before"], last["after"]) == (
        "status_id", now["Done"], now["Ready"],
    )  # fmt: skip
    assert last["actor_id"] == str(org.owner.id)
    r = await org.owner.http.post(f"{org.path}/tasks/{binned['id']}/restore")
    assert r.json()["status_id"] == now["Ready"]["id"]
    # One open status must stay
    for name in ("Backlog", "In progress"):
        r = await org.owner.http.delete(
            at(org, f"/statuses/{now[name]['id']}"), params={"move_to": now["Ready"]["id"]}
        )
        assert r.status_code == 204
    r = await org.owner.http.delete(at(org, f"/statuses/{now['Ready']['id']}"))
    assert r.json()["code"] == "last_open_status"


# --- trash ------------------------------------------------------------------


async def test_a_task_goes_and_comes_back_with_its_subtasks(world: World) -> None:
    org = await world.org("Bin")
    top = await new_task(org, title="Top")
    middle = await new_task(org, title="Middle", parent_id=top["id"])
    await new_task(org, title="Bottom", parent_id=middle["id"])
    early = await new_task(org, title="Early", parent_id=top["id"])
    for t in (early, top):
        r = await org.owner.http.delete(f"{org.path}/tasks/{t['id']}")
        assert r.status_code == 204, r.text
    assert await titles(org) == {"First"}
    for t in (top, middle):
        assert (await org.owner.http.get(f"{org.path}/tasks/{t['id']}")).status_code == 404
        assert (await org.owner.http.delete(f"{org.path}/tasks/{t['id']}")).status_code == 404

    r = await org.owner.http.get(at(org, "/trash"), params={"limit": 1})
    assert [(t["title"], t["subtasks"]) for t in r.json()["items"]] == [("Top", 2)]
    r = await org.owner.http.get(at(org, "/trash"), params={"cursor": r.json()["next_cursor"]})
    assert [(t["title"], t["subtasks"]) for t in r.json()["items"]] == [("Early", 0)]
    # Only as it went: with the task it went with
    r = await org.owner.http.post(f"{org.path}/tasks/{middle['id']}/restore")
    assert r.status_code == 404

    r = await org.owner.http.post(f"{org.path}/tasks/{top['id']}/restore")
    assert r.status_code == 200, r.text
    assert (r.json()["children"], r.json()["version"]) == (1, top["version"] + 2)
    assert await titles(org) == {"First", "Top", "Middle", "Bottom"}
    r = await org.owner.http.post(f"{org.path}/tasks/{early['id']}/restore")
    assert r.json()["parent_id"] == top["id"]
    assert [c["field"] for c in await history(org, early)] == ["restored", "trashed", "created"]
    r = await org.owner.http.post(f"{org.path}/tasks/{early['id']}/restore")
    assert r.status_code == 404
    found = [a for a, _ in await audited(world, org) if a.startswith("task.")]
    assert found == ["task.trashed", "task.trashed", "task.restored", "task.restored"]


async def test_a_task_whose_parent_is_gone_stands_on_its_own(world: World) -> None:
    org = await world.org("Orphans")
    top, middle, holder = [await new_task(org, title=t) for t in ("Top", "Middle", "Holder")]
    child = await new_task(org, title="Child", parent_id=top["id"])
    grandchild = await new_task(org, title="Grandchild", parent_id=child["id"])
    await org.owner.http.delete(f"{org.path}/tasks/{child['id']}")
    # The parent is now one level down, where a child with its own subtask no longer fits
    r = await change(org, org.owner, top, 1, parent_id=holder["id"])
    assert r.status_code == 200, r.text
    r = await org.owner.http.post(f"{org.path}/tasks/{child['id']}/restore")
    assert r.json()["parent_id"] is None
    first = next(c for c in await history(org, child) if c["field"] == "parent_id")
    assert (first["before"]["title"], first["after"]) == ("Top", None)
    r = await org.owner.http.get(f"{org.path}/tasks/{grandchild['id']}")
    assert r.json()["parent_id"] == child["id"]
    # And one whose parent is in the trash
    under = await new_task(org, title="Under", parent_id=middle["id"])
    for t in (under, middle):
        await org.owner.http.delete(f"{org.path}/tasks/{t['id']}")
    r = await org.owner.http.post(f"{org.path}/tasks/{under['id']}/restore")
    assert r.json()["parent_id"] is None


async def test_who_may_use_the_trash(world: World) -> None:
    org = await world.org("Bin rules")
    worker = await world.join(org, project_role="contributor")
    manager = await world.join(org, project_role="manager")

    async def trash(who: Person, task: dict[str, Any]) -> int:
        return (await who.http.delete(f"{org.path}/tasks/{task['id']}")).status_code

    async def restore(who: Person, task: dict[str, Any]) -> int:
        return (await who.http.post(f"{org.path}/tasks/{task['id']}/restore")).status_code

    mine = await new_task(org, worker, title="Mine")
    for who, code in ((org.member, 404), (org.viewer, 403)):
        assert await trash(who, mine) == code
        assert (await who.http.get(at(org, "/trash"))).status_code == code
    given = await new_task(org, title="Given", owner_id=str(worker.id))
    assert await trash(worker, given) == 403, "owned, but created by someone else"
    theirs = await new_task(org, title="Theirs", parent_id=mine["id"])
    assert await trash(worker, mine) == 403, "holds a subtask of someone else"
    assert await trash(manager, theirs) == 204
    assert await trash(worker, mine) == 204
    r = await worker.http.get(at(org, "/trash"))
    assert [t["title"] for t in r.json()["items"]] == ["Mine"]
    assert await restore(worker, theirs) == 404
    for who, code in ((org.member, 404), (org.viewer, 403), (worker, 200)):
        assert await restore(who, mine) == code
    assert await trash(manager, mine) == 204
    assert await restore(worker, mine) == 404, "a manager put it there"
    assert await restore(manager, mine) == 200


# --- archive and delete -----------------------------------------------------


async def test_nothing_changes_in_an_archived_project(world: World) -> None:
    org = await world.org("Archive")
    http = org.owner.http
    binned = await new_task(org, title="Binned")
    await http.delete(f"{org.path}/tasks/{binned['id']}")
    r = await http.post(at(org, "/archive"))
    assert r.json()["archived_at"]
    assert r.json()["actions"] == ["can_manage", "can_view_budget"]
    version = r.json()["version"]
    assert (await http.post(at(org, "/archive"))).json()["version"] == version, "twice is once"

    one, label, field = await statuses(org), org.label["id"], org.extra["id"]
    ready = one["Ready"]["id"]
    task = f"{org.path}/tasks/{org.task['id']}"
    new = {"project_id": org.project["id"], "title": "Late"}
    v1, v = {"If-Match": '"1"'}, {"If-Match": f'"{version}"'}
    tries: list[tuple[str, str, dict[str, Any]]] = [
        ("POST", f"{org.path}/tasks", {"json": new}),
        ("PATCH", task, {"json": {"title": "Late"}, "headers": v1}),
        ("PATCH", task, {"json": {"label_ids": [label]}, "headers": v1}),
        ("DELETE", task, {}),
        ("POST", f"{org.path}/tasks/{binned['id']}/restore", {}),
        ("PATCH", at(org), {"json": {"name": "Late"}, "headers": v}),
        ("POST", at(org, "/updates"), {"json": {"health": "at_risk", "reason": "Late"}}),
        ("POST", at(org, "/labels"), {"json": {"name": "Late"}}),
        ("PUT", at(org, f"/labels/{label}"), {"json": {"name": "Late"}}),
        ("DELETE", at(org, f"/labels/{label}"), {}),
        ("POST", at(org, "/fields"), {"json": {"name": "Late", "kind": "text"}}),
        ("PUT", at(org, f"/fields/{field}"), {"json": {"name": "Late"}, "headers": v1}),
        ("DELETE", at(org, f"/fields/{field}"), {}),
        ("POST", at(org, "/views"), {"json": {"name": "Late", "settings": {}}}),
        ("POST", at(org, "/statuses"), {"json": {"name": "Late", "category": "ready"}}),
        ("PUT", at(org, f"/statuses/{ready}"), {"json": {"name": "Late"}}),
        ("PUT", at(org, "/statuses/order"), {"json": {"ids": [s["id"] for s in one.values()]}}),
        ("DELETE", at(org, f"/statuses/{ready}"), {}),
    ]
    for method, path, call in tries:
        r = await http.request(method, path, **call)
        assert (r.status_code, r.json()["code"]) == (409, "project_archived"), (method, path)
    # It can still be read, and who may read it can still be managed
    assert await titles(org) == {"First"}
    r = await http.post(at(org, "/members"), json={"id": str(org.member.id), "role": "viewer"})
    assert r.status_code == 201, r.text
    listed = (await http.get(f"{org.path}/projects")).json()["items"]
    assert listed == []
    r = await http.get(f"{org.path}/projects", params={"archived": True})
    assert [p["id"] for p in r.json()["items"]] == [org.project["id"]]

    r = await http.post(at(org, "/unarchive"))
    assert (r.json()["archived_at"], "can_create_task" in r.json()["actions"]) == (None, True)
    assert (await http.post(f"{org.path}/tasks", json=new)).status_code == 201


async def test_a_deleted_project_is_closed_until_restored(world: World) -> None:
    org = await world.org("Deleting")
    worker = await world.join(org, project_role="contributor")
    administrator = await world.join(org, "administrator")
    lead = await world.join(org, project_role="lead")
    task = f"{org.path}/tasks/{org.task['id']}"
    for who, code in ((org.member, 404), (administrator, 404), (worker, 403)):
        for method, path in (("DELETE", ""), ("POST", "/archive"), ("POST", "/export")):
            r = await who.http.request(method, at(org, path))
            assert r.status_code == code, (method, path)
    assert (await lead.http.delete(at(org))).status_code == 204

    for who in (org.owner, lead, worker):
        for path in (at(org), task, at(org, "/members"), at(org, "/updates"), at(org, "/trash")):
            assert (await who.http.get(path)).status_code == 404
        assert (await who.http.get(f"{org.path}/projects")).json()["items"] == []
    for who, seen in ((worker, 0), (org.member, 0), (lead, 1), (administrator, 1)):
        found = (await who.http.get(f"{org.path}/deleted-projects")).json()
        assert [p["id"] for p in found] == [org.project["id"]] * seen
    for who in (worker, org.member):
        assert (await who.http.post(at(org, "/restore"))).status_code == 404

    assert (await administrator.http.post(at(org, "/restore"))).status_code == 204
    assert (await administrator.http.get(at(org))).status_code == 404, "restoring gives no access"
    assert (await worker.http.get(task)).status_code == 200
    assert (await lead.http.post(at(org, "/restore"))).status_code == 404
    found = [
        a for a, _ in await audited(world, org) if a in ("project.deleted", "project.restored")
    ]
    assert found == ["project.deleted", "project.restored"]


async def test_closing_a_project_reaches_the_engine_by_event_too(world: World) -> None:
    """The call made right after saving is best effort."""

    def happened(field: str) -> Envelope:
        return Envelope(
            id=uuid7(), type=PROJECT_CHANGED.name, source="/core/work", subject=str(uuid7()),
            time="2026-01-01T00:00:00Z", partitionkey="p", sequence=1, orgid=uuid7(), cellid=1,
            actorid=None, data={"version": 2, "changed": [field]},
        )  # fmt: skip

    assert grants.changes_access(happened("deleted"))
    assert grants.changes_access(happened("visibility"))
    assert not grants.changes_access(happened("name"))


# --- removed for good -------------------------------------------------------


async def test_the_trash_is_emptied_after_30_days(world: World) -> None:
    org = await world.org("Emptying")
    old, recent = [await new_task(org, title=t) for t in ("Old", "Recent")]
    child = await new_task(org, title="Old child", parent_id=old["id"])
    kept = await new_task(org, title="Recent child", parent_id=recent["id"])
    for t in (old, recent):
        await org.owner.http.delete(f"{org.path}/tasks/{t['id']}")
    await aged(world, org, "task", old["id"], 31)
    await aged(world, org, "task", recent["id"], 29)
    r = await org.owner.http.post(f"{org.path}/tasks/{old['id']}/restore")
    assert r.status_code == 404
    await empty_all(world)
    for t, n in ((old, 0), (child, 0), (recent, 1), (kept, 1)):
        assert await left(world, org, "task", "id", t["id"]) == n
        assert (await left(world, org, "change", "task_id", t["id"]) > 0) == bool(n)
    r = await org.owner.http.post(f"{org.path}/tasks/{recent['id']}/restore")
    assert (r.status_code, r.json()["children"]) == (200, 1)
    assert await titles(org) == {"First", "Recent", "Recent child"}


async def test_a_project_is_removed_with_all_it_held(world: World) -> None:
    org = await world.org("Whole")
    http = org.owner.http
    other = (await http.post(f"{org.path}/projects", json={"name": "Other", "code": "OTH"})).json()
    await change(org, org.owner, org.task, 1, label_ids=[org.label["id"]])
    await http.post(at(org, "/updates"), json={"health": "at_risk", "reason": "Going"})
    for p in (org.project, other):
        assert (await http.delete(f"{org.path}/projects/{p['id']}")).status_code == 204
    await aged(world, org, "project", org.project["id"], 31)
    await aged(world, org, "project", other["id"], 29)
    await empty_all(world)
    for table in ("task", "change", "label", "task_label", "custom_field", "saved_view",
                  "workflow_status", "project_member", "project_update"):  # fmt: skip
        assert await left(world, org, table, "project_id", org.project["id"]) == 0, table
    assert await left(world, org, "project", "id", org.project["id"]) == 0
    r = await http.post(f"{org.path}/projects/{other['id']}/restore")
    assert r.status_code == 204
    assert (await http.get(f"{org.path}/projects/{other['id']}")).status_code == 200


async def test_the_clean_up_can_reach_nothing_else(world: World) -> None:
    """Even a mistake in the job cannot remove what has not expired, or read any content."""
    org = await world.org("Out of reach")
    relay = create_async_engine(settings().relay_database_url)
    async with relay.begin() as conn:
        for table in ("task", "project", "change", "label", "custom_field", "saved_view",
                      "workflow_status", "project_member"):  # fmt: skip
            column = "id" if table == "project" else "project_id"
            gone = await conn.execute(
                text(f"DELETE FROM work.{table} WHERE {column} = :p"), {"p": org.project["id"]}
            )
            assert gone.rowcount == 0, table
    for sql in ("SELECT title FROM work.task", "SELECT after FROM work.change",
                "UPDATE work.task SET deleted_at = now()"):  # fmt: skip
        with pytest.raises(ProgrammingError, match="permission denied"):
            async with relay.begin() as conn:
                await conn.execute(text(sql))
    await relay.dispose()


# --- export -----------------------------------------------------------------


async def test_a_project_leaves_as_files(world: World) -> None:
    org = await world.org("Files")
    words = {"type": "paragraph", "content": [{"type": "text", "text": "First line"}]}
    more = {"type": "paragraph", "content": [{"type": "text", "text": "Second"}]}
    task = await new_task(
        org, title="=1+1", estimate_secs=5400, label_ids=[org.label["id"]],
        parent_id=org.task["id"], description={"type": "doc", "content": [words, more]},
    )  # fmt: skip
    await change(org, org.owner, task, 1, owner_id=None, title="=2+2")
    binned = await new_task(org, title="Binned")
    await org.owner.http.delete(f"{org.path}/tasks/{binned['id']}")
    r = await org.owner.http.post(at(org, "/export"))
    assert r.status_code == 200, r.text
    assert r.headers["content-type"] == "application/zip"
    z = zipfile.ZipFile(io.BytesIO(r.content))
    assert sorted(z.namelist()) == ["history.csv", "project.json", "tasks.csv"]

    whole = json.loads(z.read("project.json"))
    assert (whole["code"], whole["labels"][0]["name"]) == ("WEB", "Hidden label")
    assert {m["name"] for m in whole["members"]} == {"Files-owner", "viewer"}
    assert [t["title"] for t in whole["tasks"]] == ["First", "=2+2"]
    assert whole["tasks"][1]["description"]["type"] == "doc"
    rows = list(csv.DictReader(io.StringIO(z.read("tasks.csv").decode())))
    assert rows[1]["title"] == "'=2+2", "a spreadsheet must not run it"
    assert (rows[1]["parent"], rows[1]["estimate_hours"]) == ("WEB-1", "1.5")
    assert rows[1]["description"] == "First line\nSecond"
    assert rows[0]["owner"] == "Files-owner"
    past = list(csv.DictReader(io.StringIO(z.read("history.csv").decode())))
    owner = next(h for h in past if h["field"] == "owner_id")
    assert (owner["task"], owner["before"], owner["after"]) == ("WEB-2", "Files-owner", "")
    assert "Binned" not in str(z.read("tasks.csv")) + str(z.read("history.csv"))
    assert "project.exported" in [a for a, _ in await audited(world, org)]
