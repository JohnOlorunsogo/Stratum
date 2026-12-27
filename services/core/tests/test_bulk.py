"""TSK-7: many tasks at once, with one undo."""

import asyncio
import time
from typing import Any
from uuid import UUID, uuid7

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from core.kit.config import settings
from core.kit.db import Module
from core.work.bulk import forget_old
from core.work.trash import empty
from tests.test_fields import add as add_field
from tests.test_work import change, new_task
from tests.world import Org, Person, World


def at(org: Org, action: str, project: dict[str, Any] | None = None) -> str:
    return f"{org.path}/projects/{(project or org.project)['id']}/bulk-{action}"


async def bulk(
    org: Org, action: str, tasks: list[dict[str, Any]], who: Person | None = None,
    project: dict[str, Any] | None = None, status: int = 200, **body: Any,
) -> dict[str, Any]:  # fmt: skip
    picked = [{"id": t["id"], "version": t["version"]} for t in tasks]
    r = await (who or org.owner).http.post(
        at(org, action, project), json={"tasks": picked} | body
    )  # fmt: skip
    assert r.status_code == status, r.text
    return dict(r.json())


async def undo(org: Org, change_id: str, who: Person | None = None) -> dict[str, Any]:
    r = await (who or org.owner).http.post(f"{org.path}/bulk-changes/{change_id}/undo")
    assert r.status_code == 200, r.text
    return dict(r.json())


async def now(org: Org, task: dict[str, Any], who: Person | None = None) -> dict[str, Any]:
    r = await (who or org.owner).http.get(f"{org.path}/tasks/{task['id']}")
    assert r.status_code == 200, r.text
    return dict(r.json())


async def listed(org: Org, project: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    where = {"project_id": (project or org.project)["id"], "limit": 1000}
    r = await org.owner.http.get(f"{org.path}/tasks", params=where)
    assert r.status_code == 200, r.text
    return list(r.json()["items"])


async def project_of(org: Org, name: str, who: Person | None = None) -> dict[str, Any]:
    r = await (who or org.owner).http.post(
        f"{org.path}/projects", json={"name": name, "code": f"T{uuid7().hex[-6:].upper()}"}
    )
    assert r.status_code == 201, r.text
    return dict(r.json())


async def past(org: Org, task: dict[str, Any]) -> list[tuple[str, Any, Any]]:
    r = await org.owner.http.get(f"{org.path}/tasks/{task['id']}/history", params={"limit": 200})
    return [(c["field"], c["before"], c["after"]) for c in r.json()["items"]]


def why(outcome: dict[str, Any]) -> dict[str, str]:
    return {s["title"] or s["task_id"]: s["code"] for s in outcome["skipped"]}


WANTED = ("status_id", "priority", "owner_id", "contributor_ids", "label_ids", "due_on", "custom")


async def test_edit_and_undo(world: World) -> None:
    org = await world.org("Bulk edit")
    helper = await world.join(org, project_role="contributor")
    pages = await add_field(org, "Pages", "number")
    status = {s["name"]: s["id"] for s in org.project["statuses"]}
    a = await new_task(org, title="A", contributor_ids=[str(helper.id)], custom={pages["id"]: 3})
    b = await new_task(org, title="B", label_ids=[org.label["id"]], due_on="2026-04-01")
    before = [await now(org, t) for t in (a, b)]
    done = await bulk(
        org, "edit", [a, b],
        values={
            "status_id": status["Done"], "priority": 0, "owner_id": str(helper.id),
            "due_on": "2026-05-01", "custom": {pages["id"]: 9},
            "add_label_ids": [org.label["id"]],
        },
    )  # fmt: skip
    assert (done["tasks"], done["skipped"]) == (2, [])
    for t in (a, b):
        seen = await now(org, t)
        assert (seen["priority"], seen["due_on"], seen["version"]) == (0, "2026-05-01", 2)
        assert (seen["owner_id"], seen["contributor_ids"]) == (str(helper.id), [])
        assert (seen["label_ids"], seen["custom"]) == ([org.label["id"]], {pages["id"]: 9})
        assert seen["completed_at"]
    r = await org.owner.http.get(f"{org.path}/projects/{org.project['id']}/bulk-changes")
    assert [(c["id"], c["kind"], c["tasks"]) for c in r.json()] == [(done["id"], "edit", 2)]
    # It is nobody else's to undo, or to know of
    r = await helper.http.get(f"{org.path}/projects/{org.project['id']}/bulk-changes")
    assert r.json() == []
    r = await helper.http.post(f"{org.path}/bulk-changes/{done['id']}/undo")
    assert r.status_code == 404

    back = await undo(org, done["id"])
    assert (back["tasks"], back["skipped"]) == (2, [])
    for t, was in zip((a, b), before, strict=True):
        seen = await now(org, t)
        assert {f: seen[f] for f in WANTED} == {f: was[f] for f in WANTED}
        assert seen["completed_at"] is None
    assert ("priority", 0, 2) in await past(org, a)
    r = await org.owner.http.post(f"{org.path}/bulk-changes/{done['id']}/undo")
    assert (r.status_code, r.json()["code"]) == (409, "cannot_undo")


async def test_what_stays_as_it_was(world: World) -> None:
    org = await world.org("Left alone")
    a, b, c, d = [await new_task(org, title=t) for t in "ABCD"]
    await change(org, org.owner, b, 1, start_on="2026-06-01")
    await org.owner.http.delete(f"{org.path}/tasks/{c['id']}")
    d = (await change(org, org.owner, d, 1, start_on="2026-06-01")).json()
    done = await bulk(org, "edit", [a, b, c, d], values={"due_on": "2026-05-01"})
    # What the database refuses for one task leaves the others saved
    assert done["tasks"] == 1
    assert why(done) == {"B": "changed", c["id"]: "gone", "D": "dates_out_of_order"}
    assert [(await now(org, t))["due_on"] for t in (a, b, d)] == ["2026-05-01", None, None]
    # Nothing changed, so there is nothing to undo
    a = await now(org, a)
    done = await bulk(org, "edit", [a], values={"due_on": "2026-05-01"})
    assert (done["id"], done["tasks"], (await now(org, a))["version"]) == (None, 1, a["version"])


async def test_undo_keeps_what_someone_did_since(world: World) -> None:
    org = await world.org("Since")
    a, b = [await new_task(org, title=t, due_on="2026-04-01") for t in "AB"]
    done = await bulk(org, "edit", [a, b], values={"priority": 0, "due_on": "2026-05-01"})
    await change(org, org.owner, a, 2, priority=1, title="A, renamed")
    back = await undo(org, done["id"])
    assert (back["tasks"], why(back)) == (2, {"A, renamed": "changed"})
    seen = await now(org, a)
    assert (seen["priority"], seen["due_on"], seen["title"]) == (1, "2026-04-01", "A, renamed")


@pytest.mark.parametrize("role", ["", "viewer", "contributor", "manager", "lead"])
async def test_each_role(world: World, role: str) -> None:
    """The same rules as for one task: see `may_change`."""
    org = await world.org(f"Roles {role}")
    who = await world.join(org, project_role=role)
    mine = await new_task(org, title="Mine", owner_id=str(who.id)) if role else org.task
    if role == "viewer":
        mine = await new_task(org, title="Mine")
    other = await new_task(org, title="Other")
    target = await project_of(org, "Target")
    leads = role in ("manager", "lead")
    refused = {"": 404, "viewer": 403}.get(role)
    if refused:
        for action, body in (
            ("edit", {"values": {"priority": 0}}), ("trash", {}),
            ("copy", {"to_project_id": org.project["id"]}),
            ("move", {"to_project_id": target["id"]}),
        ):  # fmt: skip
            await bulk(org, action, [mine], who, status=refused, **body)
        return
    done = await bulk(org, "edit", [mine, other], who, values={"priority": 0})
    assert why(done) == ({} if leads else {"Other": "not_allowed"})
    mine = await now(org, mine)
    done = await bulk(org, "edit", [mine], who, values={"due_on": "2026-05-01"})
    assert why(done) == ({} if leads else {"Mine": "not_allowed"})
    mine = await now(org, mine)
    # To a project they cannot see
    for action in ("move", "copy"):
        # Refused for their own project first, so the answer says nothing of the other
        status = 404 if leads or action == "copy" else 403
        await bulk(org, action, [mine], who, status=status, to_project_id=target["id"])
    r = await who.http.post(
        at(org, "fit"), json={"task_ids": [mine["id"]], "to_project_id": target["id"]}
    )
    assert r.status_code == 404
    # To one of their own. Taking work away is for those who may edit all of it
    own = await project_of(org, f"Own {role}", who)
    done = await bulk(org, "copy", [mine], who, to_project_id=own["id"])
    assert done["tasks"] == 1
    await bulk(
        org, "move", [mine], who, status=200 if leads else 403, to_project_id=own["id"]
    )  # fmt: skip
    if leads:
        return
    done = await bulk(org, "copy", [other], who, to_project_id=org.project["id"])
    copy = next(t for t in await listed(org) if t["title"] == "Copy of Other")
    assert copy["owner_id"] == str(who.id), "they cannot give work to others"
    done = await bulk(org, "trash", [mine, other, copy], who)
    assert (done["tasks"], why(done)) == (1, {"Mine": "not_allowed", "Other": "not_allowed"})


async def test_trash_and_undo(world: World) -> None:
    org = await world.org("Bulk trash")
    parent = await new_task(org, title="Parent")
    child = await new_task(org, title="Child", parent_id=parent["id"])
    alone, stale = [await new_task(org, title=t) for t in ("Alone", "Stale")]
    await change(org, org.owner, stale, 1, priority=0)
    parent = await now(org, parent)
    # A parent and its subtask together are deleted once
    done = await bulk(org, "trash", [child, alone, parent, stale])
    assert (done["tasks"], why(done)) == (3, {"Stale": "changed"})
    assert {t["title"] for t in await listed(org)} == {"First", "Stale"}
    await org.owner.http.post(f"{org.path}/tasks/{alone['id']}/restore")
    back = await undo(org, done["id"])
    assert (back["tasks"], why(back)) == (1, {alone["id"]: "gone"})
    assert {t["title"] for t in await listed(org)} == {"First", "Stale", "Parent", "Child", "Alone"}
    assert (await now(org, child))["parent_id"] == parent["id"]


async def two_projects(world: World, org: Org) -> dict[str, Any]:
    """One that has some of the same things, under other ids."""
    http = org.owner.http
    target = await project_of(org, "Target")
    on = f"{org.path}/projects/{target['id']}"
    for path, body in (
        ("labels", {"name": "hidden LABEL"}),
        ("statuses", {"name": "Client review", "category": "active"}),
        ("fields", {"name": "phase", "kind": "choice", "choices": ["final"]}),
        ("fields", {"name": "Pages", "kind": "text"}),
    ):
        assert (await http.post(f"{on}/{path}", json=body)).status_code == 201
    return dict((await http.get(on)).json())


async def test_move_and_undo(world: World) -> None:
    org = await world.org("Moving")
    outsider = await world.join(org, project_role="contributor")
    target = await two_projects(world, org)
    review = (
        await org.owner.http.post(
            f"{org.path}/projects/{org.project['id']}/statuses",
            json={"name": "Second look", "category": "active"},
        )
    ).json()
    phase = await add_field(org, "Phase", "choice", choices=["Draft", "Final"])
    pages = await add_field(org, "Pages", "number")
    draft, final = (c["id"] for c in phase["choices"])
    parent = await new_task(
        org, title="Parent", owner_id=str(outsider.id), status_id=review["id"],
        label_ids=[org.label["id"]], custom={phase["id"]: final, pages["id"]: 4},
        description={"type": "doc", "content": [
            {"type": "paragraph", "content": [{"type": "text", "text": "Words"}]}]},
    )  # fmt: skip
    child = await new_task(
        org, title="Child", parent_id=parent["id"], custom={phase["id"]: draft},
        contributor_ids=[str(outsider.id)],
    )  # fmt: skip
    binned = await new_task(org, title="Binned", parent_id=parent["id"])
    await org.owner.http.delete(f"{org.path}/tasks/{binned['id']}")
    was = [await now(org, t) for t in (parent, child)]

    r = await org.owner.http.post(
        at(org, "fit"), json={"task_ids": [parent["id"]], "to_project_id": target["id"]}
    )
    assert r.status_code == 200, r.text
    fit = r.json()
    names = [(s["before"]["name"], s["after"]["name"]) for s in fit["statuses"]]
    assert (fit["tasks"], names) == (2, [("Backlog", "Backlog"), ("Second look", "In progress")])
    assert {f["name"]: f["tasks"] for f in fit["fields"]} == {"Phase": 1, "Pages": 1}
    assert fit["labels"] == []
    lost = [{"user_id": str(outsider.id), "tasks": 1}]
    assert (fit["owners"], fit["contributors"]) == (lost, lost)

    there = {s["name"]: s["id"] for s in target["statuses"]}
    done = await bulk(
        org, "move", [was[0]], to_project_id=target["id"],
        statuses={review["id"]: there["Client review"]},
    )  # fmt: skip
    assert (done["tasks"], done["skipped"]) == (2, [])
    assert [t["title"] for t in await listed(org)] == ["First"]
    a, b = await listed(org, target)
    assert (a["title"], a["number"], b["title"], b["number"]) == ("Parent", 1, "Child", 2)
    assert (a["id"], b["parent_id"]) == (parent["id"], parent["id"])
    assert a["status_id"] == there["Client review"]
    assert a["label_ids"] == [target["labels"][0]["id"]]
    own = next(f for f in target["fields"] if f["name"] == "phase")
    assert (a["custom"], b["custom"]) == ({own["id"]: own["choices"][0]["id"]}, {})
    assert (a["owner_id"], b["contributor_ids"]) == (None, [])
    seen = {f: (x, y) for f, x, y in await past(org, a) if f != "custom"}
    code = target["code"]
    assert seen["project_id"] == (
        {"id": org.project["id"], "code": "WEB", "number": 2},
        {"id": target["id"], "code": code, "number": 1},
    )
    assert "label_ids" not in seen, "the same label, so nothing changed"
    assert seen["owner_id"] == (str(outsider.id), None)
    # Whoever is only on the old project cannot follow it
    r = await outsider.http.get(f"{org.path}/tasks/{parent['id']}")
    assert r.status_code == 404
    # The next task there gets the next number
    assert (await new_task(org, project_id=target["id"]))["number"] == 3
    # What stayed in the trash stands on its own
    r = await org.owner.http.post(f"{org.path}/tasks/{binned['id']}/restore")
    assert (r.status_code, r.json()["parent_id"]) == (200, None)

    back = await undo(org, done["id"])
    assert (back["tasks"], back["skipped"]) == (2, [])
    for t in was:
        same = await now(org, t)
        for gone in ("version", "children"):
            same.pop(gone), t.pop(gone)
        assert same == t
    assert [t["title"] for t in await listed(org)] == ["First", "Parent", "Child", "Binned"]


async def test_a_moved_task_that_changed_stays_there(world: World) -> None:
    org = await world.org("Moved and changed")
    target = await project_of(org, "Target")
    a, b = [await new_task(org, title=t) for t in "AB"]
    child = await new_task(org, title="Child of B", parent_id=b["id"])
    done = await bulk(org, "move", [a, await now(org, b)], to_project_id=target["id"])
    await change(org, org.owner, child, 2, priority=0)
    # Its place was taken meanwhile
    filler = await new_task(org, title="Filler")
    async with world.run.db.transaction(Module.WORK, org_id=org.id) as tx:
        await tx.run(
            "UPDATE work.task SET rank = :rank WHERE id = :id", rank=a["rank"], id=filler["id"]
        )
    back = await undo(org, done["id"])
    assert (back["tasks"], why(back)) == (1, {"B": "changed", "Child of B": "changed"})
    assert [t["title"] for t in await listed(org)] == ["First", "Filler", "A"]
    assert [t["title"] for t in await listed(org, target)] == ["B", "Child of B"]
    ranks = [t["rank"] for t in await listed(org)]
    assert len(set(ranks)) == 3


async def test_copy_and_undo(world: World) -> None:
    org = await world.org("Copying")
    target = await two_projects(world, org)
    parent = await new_task(org, title="Parent", label_ids=[org.label["id"]], due_on="2026-04-01")
    await new_task(org, title="Child", parent_id=parent["id"])
    done = await bulk(org, "copy", [parent], to_project_id=org.project["id"])
    assert done["tasks"] == 2
    copy, under = (await listed(org))[-2:]
    assert (copy["title"], copy["due_on"]) == ("Copy of Parent", "2026-04-01")
    assert (under["title"], under["parent_id"]) == ("Child", copy["id"])
    assert (await undo(org, done["id"]))["tasks"] == 2
    assert [t["title"] for t in await listed(org)] == ["First", "Parent", "Child"]

    done = await bulk(org, "copy", [parent, org.task], to_project_id=target["id"])
    copies = {t["title"]: t for t in await listed(org, target)}
    assert set(copies) == {"First", "Parent", "Child"}
    assert copies["Parent"]["label_ids"] == [target["labels"][0]["id"]]
    # Someone has worked on a copy, so it stays, and so does what it belongs to
    await change(org, org.owner, copies["Child"], 1, priority=0)
    back = await undo(org, done["id"])
    assert (back["tasks"], why(back)) == (1, {"Parent": "changed", "Child": "changed"})
    assert {t["title"] for t in await listed(org, target)} == {"Parent", "Child"}


async def test_limits(world: World) -> None:
    org = await world.org("Limits")
    many = [{"id": str(uuid7()), "version": 1} for _ in range(201)]
    r = await org.owner.http.post(at(org, "trash"), json={"tasks": many})
    assert r.status_code == 422
    r = await org.owner.http.post(at(org, "edit"), json={"tasks": many[:1], "values": {}})
    assert r.status_code == 422
    r = await org.owner.http.post(
        at(org, "edit"), json={"tasks": many[:1], "values": {"title": "All the same"}}
    )
    assert r.status_code == 422
    here = {"to_project_id": org.project["id"]}
    assert (await bulk(org, "move", [org.task], status=422, **here))["code"] == "same_project"
    archived = await project_of(org, "Archived")
    await org.owner.http.post(f"{org.path}/projects/{archived['id']}/archive")
    for action in ("move", "copy"):
        got = await bulk(org, action, [org.task], status=409, to_project_id=archived["id"])
        assert got["code"] == "project_archived"
    # Tasks of another project, or another organization, are simply not here
    b = world.b
    done = await bulk(org, "edit", [b.task], values={"priority": 0})
    assert (done["tasks"], why(done)) == (0, {b.task["id"]: "gone"})
    await bulk(org, "move", [org.task], status=404, to_project_id=b.project["id"])
    await bulk(org, "copy", [org.task], status=404, to_project_id=b.project["id"])


async def test_the_same_request_twice_changes_once(world: World) -> None:
    org = await world.org("Twice")
    body = {
        "tasks": [{"id": org.task["id"], "version": 1}], "to_project_id": org.project["id"]
    }  # fmt: skip
    key = {"Idempotency-Key": f"copy-{uuid7()}"}
    replies = await asyncio.gather(
        *(org.owner.http.post(at(org, "copy"), json=body, headers=key) for _ in range(2))
    )
    assert replies[0].json() == replies[1].json()
    assert len(await listed(org)) == 2


async def test_two_at_once_do_not_wait_for_each_other(world: World) -> None:
    """The same tasks, picked in opposite orders, beside single changes, labels and moves."""
    org = await world.org("At once")
    target = await project_of(org, "Target")
    tasks = [await new_task(org, title=str(i), label_ids=[org.label["id"]]) for i in range(30)]
    path = f"{org.path}/projects/{org.project['id']}/labels/{org.label['id']}"
    done = await asyncio.wait_for(
        asyncio.gather(
            bulk(org, "edit", tasks, values={"priority": 0, "add_label_ids": [org.label["id"]]}),
            bulk(org, "edit", tasks[::-1], values={"priority": 1}),
            bulk(org, "move", tasks[10:20], to_project_id=target["id"]),
            *(change(org, org.owner, t, 1, estimate_secs=60) for t in tasks[::3]),
            org.owner.http.delete(path),
        ),
        10,
    )
    assert done[-1].status_code == 204
    for i, r in zip(range(0, 30, 3), done[3:-1], strict=True):
        # One that moves in between has left the project where the right to change it was checked
        assert r.status_code in ({200, 412, 404} if 10 <= i < 20 else {200, 412}), r.text
    here, there = await listed(org), await listed(org, target)
    assert len(here) + len(there) == 31


async def test_200_tasks_take_a_moment(world: World) -> None:
    org = await world.org("Quick")
    target = await project_of(org, "Target")
    async with world.run.db.transaction(Module.WORK, org_id=org.id) as tx:
        await tx.run(
            "INSERT INTO work.task (org_id, project_id, number, title, status_id, rank, created_by)"
            " SELECT org_id, project_id, n, 'Task ' || n, status_id, 'k' || lpad(n::text, 5, '0'),"
            " created_by FROM work.task, generate_series(100, 298) n WHERE id = :id",
            id=UUID(org.task["id"]),
        )
        await tx.run(
            "UPDATE work.project SET next_task_number = 300 WHERE id = :id",
            id=UUID(org.project["id"]),
        )
    took = {}

    async def timed(name: str, wait: Any) -> dict[str, Any]:
        start = time.perf_counter()
        done = dict(await wait)
        took[name] = time.perf_counter() - start
        assert (done["tasks"], done["skipped"]) == (200, []), name
        return done

    edit = await timed("edit", bulk(org, "edit", await listed(org), values={"priority": 0}))
    await timed("undo", undo(org, edit["id"]))
    move = await timed("move", bulk(org, "move", await listed(org), to_project_id=target["id"]))
    await timed("undo move", undo(org, move["id"]))
    copy = await timed("copy", bulk(org, "copy", await listed(org), to_project_id=target["id"]))
    await timed("undo copy", undo(org, copy["id"]))
    trash = await timed("trash", bulk(org, "trash", await listed(org)))
    await timed("undo trash", undo(org, trash["id"]))
    print({k: round(v, 2) for k, v in took.items()})
    assert max(took.values()) < 4, took


async def test_what_is_forgotten(world: World) -> None:
    """Undo ends after a day, and a deleted project does not take the history of a moved task."""
    org = await world.org("Forgetting")
    http = org.owner.http
    target = await project_of(org, "Target")
    a = await new_task(org, title="A")
    await change(org, org.owner, a, 1, priority=0)
    old = await bulk(org, "edit", [await now(org, a)], values={"priority": 1})
    new = await bulk(org, "move", [await now(org, a)], to_project_id=target["id"])
    async with world.run.db.transaction(Module.WORK, org_id=org.id) as tx:
        await tx.run(
            "UPDATE work.bulk_change SET at = now() - interval '25 hours' WHERE id = :id",
            id=UUID(old["id"]),
        )
    r = await http.get(f"{org.path}/projects/{org.project['id']}/bulk-changes")
    assert [c["id"] for c in r.json()] == [new["id"]]
    r = await http.post(f"{org.path}/bulk-changes/{old['id']}/undo")
    assert (r.status_code, r.json()["code"]) == (409, "cannot_undo")
    await http.delete(f"{org.path}/projects/{org.project['id']}")
    r = await http.post(f"{org.path}/bulk-changes/{new['id']}/undo")
    assert r.status_code == 404
    async with world.run.db.transaction(Module.WORK, org_id=org.id) as tx:
        await tx.run(
            "UPDATE work.project SET deleted_at = now() - interval '31 days' WHERE id = :id",
            id=UUID(org.project["id"]),
        )
    relay = create_async_engine(settings().relay_database_url)
    await forget_old(relay)
    while await empty(relay, world.run.db):
        pass
    await relay.dispose()
    async with world.run.db.transaction(Module.WORK, org_id=org.id) as tx:
        left = await tx.all("SELECT id FROM work.bulk_change")
        assert [str(r.id) for r in left] == [new["id"]]
        gone = await tx.conn.scalar(
            text("SELECT count(*) FROM work.project WHERE id = :id"), {"id": org.project["id"]}
        )
        assert gone == 0
    # Of a project that is gone, no more than that something changed
    assert ("priority", None, None) in await past(org, a)
