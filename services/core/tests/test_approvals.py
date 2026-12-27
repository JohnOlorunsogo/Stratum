"""CLI-6, CLI-7 and PRJ-5: approvals of exact versions and of milestones, and what is on record."""

from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid7

import pytest
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine

from core.collaboration.public import APPROVAL_REQUESTED
from core.kit.db import Database, Module
from core.kit.events import Envelope
from core.work.approved import ApprovedMilestones
from tests.test_bulk import bulk, now, past, project_of, undo
from tests.test_files import ask
from tests.test_purging import purge
from tests.test_work import change, new_task
from tests.world import Org, Person, World, audited


async def client(world: World, org: Org, name: str = "client") -> Person:
    who = await world.person(name)
    await world.add(org, who, "guest")
    r = await org.owner.http.post(
        f"{org.path}/projects/{org.project['id']}/clients", json={"email": who.email}
    )
    assert r.status_code == 200, r.text
    return who


async def wanted(org: Org, want: int = 201, who: Person | None = None, **body: Any) -> Any:
    return await ask(org, who or org.owner, "/approvals", want, method="POST", json=body)


async def answer(
    org: Org, who: Person, approval: Any, decision: str, want: int = 204, round_: int = 1,
    **more: Any,
) -> Any:  # fmt: skip
    return await ask(
        org, who, f"/portal/approvals/{approval['id']}/decide", want, method="POST",
        json={"round": round_, "decision": decision} | more,
    )  # fmt: skip


async def rounds(org: Org) -> list[dict[str, Any]]:
    found = await ask(org, org.owner, f"/projects/{org.project['id']}/approvals")
    return [r for a in found["items"] for r in a["rounds"]]


async def test_each_version_needs_its_own(world: World) -> None:
    org = await world.org("Rounds")
    kim = await client(world, org, "Kim")
    file = await world.file(org, org.owner, "Logo.txt", b"One")
    await world.scanned()
    first = await wanted(org, file_id=file["id"], file_version=1, note="Our first idea")
    assert (first["state"], first["rounds"][0]["title"]) == ("asked", "Logo.txt")
    assert (await ask(org, org.owner, f"/files/{file['id']}"))["shared"] == 1
    r = await answer(org, kim, first, "changes_requested", 422)
    assert "say what should change" in str(r)
    await answer(org, kim, first, "changes_requested", reason="Bluer, please")
    # A new version is internal, and nothing is asked about it, until someone does
    await world.file(org, org.owner, "Logo v2.txt", b"Two", file_id=file["id"])
    await world.scanned()
    assert (await ask(org, org.owner, f"/files/{file['id']}"))["shared"] == 1
    second = await wanted(org, file_id=file["id"], file_version=2)
    assert (second["id"], second["state"]) == (first["id"], "asked")
    # The first round cannot be decided again, not even by who is still looking at it
    late = await answer(org, kim, first, "approved", 409)
    assert late["code"] == "already_decided"
    await answer(org, kim, second, "approved", round_=2)
    said = [
        (r["number"], r["file_version"], r["title"], r["state"], r["decided_name"], r["reason"])
        for r in await rounds(org)
    ]
    assert said == [
        (2, 2, "Logo v2.txt", "approved", "Kim", None),
        (1, 1, "Logo.txt", "changes_requested", "Kim", "Bluer, please"),
    ]
    log = [(a, e["data"]["detail"].get("decision")) for a, e in await audited(world, org)
           if a.startswith("approval.")]  # fmt: skip
    assert log == [
        ("approval.requested", None), ("approval.decided", "changes_requested"),
        ("approval.requested", None), ("approval.decided", "approved"),
    ]  # fmt: skip


async def test_only_clients_decide_and_the_first_one_counts(world: World) -> None:
    org = await world.org("Deciders")
    kim, lee = await client(world, org, "Kim"), await client(world, org, "Lee")
    mark = await new_task(org, title="Launch", milestone=True)
    asked = await wanted(org, task_id=mark["id"])
    refused = await answer(org, org.owner, asked, "approved", 403)
    assert refused["code"] == "not_allowed"
    stranger = await world.join(org, "guest")
    await answer(org, stranger, asked, "approved", 404)
    await answer(org, kim, asked, "approved")
    # Clicking twice is no second decision, and someone else is told that it is over
    await answer(org, kim, asked, "approved")
    await answer(org, lee, asked, "changes_requested", 409, reason="No")
    assert [r["decided_name"] for r in await rounds(org)] == ["Kim"]


async def test_a_milestone_is_done_once_approved(world: World, settle: Any) -> None:
    org = await world.org("Launching")
    kim = await client(world, org, "Kim")
    done = next(s["id"] for s in org.project["statuses"] if s["category"] == "done")
    mark = await new_task(org, title="Launch", milestone=True, due_on="2026-05-01")
    r = await change(org, org.owner, mark, 1, needs_approval=True)
    asked = await wanted(org, task_id=mark["id"], wanted_by="2026-04-28")
    await settle()
    seen = await now(org, mark)
    assert (seen["client_visible"], seen["approval"]) == (True, "asked")
    await answer(org, kim, asked, "approved")
    await settle()
    seen = await now(org, mark)
    assert seen["approval"] == "approved"
    assert ("approval", "asked", "approved") in await past(org, mark)
    r = await change(org, org.owner, mark, seen["version"], status_id=done)
    assert r.status_code == 200, r.text
    feed = await ask(org, org.owner, f"/projects/{org.project['id']}/activity?topic=approvals")
    assert [(h["actor"], h["title"], h["changed"]) for h in feed["items"]] == [
        ("Kim", "Launch", ["approved"]), (feed["items"][1]["actor"], "Launch", []),
    ]  # fmt: skip


@pytest.mark.parametrize(
    "how", ["unshared", "trashed", "moved", "no milestone", "renamed", "dated", "cancelled"]
)
async def test_nobody_decides_on_what_they_cannot_see(world: World, settle: Any, how: str) -> None:
    org = await world.org("Unseen")
    kim = await client(world, org)
    mark = await new_task(org, title="Launch", milestone=True)
    asked = await wanted(org, task_id=mark["id"])
    here = await now(org, mark)
    if how == "unshared":
        r = await change(org, org.owner, here, here["version"], client_visible=False)
        assert r.status_code == 200, r.text
    elif how == "trashed":
        await org.owner.http.delete(f"{org.path}/tasks/{mark['id']}")
    elif how == "moved":
        to = await project_of(org, "Next")
        assert (await bulk(org, "move", [here], to_project_id=to["id"]))["tasks"] == 1
    else:
        cancelled = next(s["id"] for s in org.project["statuses"] if s["category"] == "cancelled")
        new: dict[str, Any] = {
            "no milestone": {"milestone": False}, "renamed": {"title": "Launch and pay"},
            "dated": {"due_on": "2026-09-01"}, "cancelled": {"status_id": cancelled},
        }[how]  # fmt: skip
        r = await change(org, org.owner, here, here["version"], **new)
        assert r.status_code == 200, r.text
    # At once, before anything in the background had its turn
    assert (await answer(org, kim, asked, "approved", 409))["code"] == "not_shared"
    await settle()
    assert [r["state"] for r in await rounds(org)] == ["withdrawn"]
    assert (await answer(org, kim, asked, "approved", 409))["code"] == "already_decided"


async def test_unsharing_or_deleting_a_file_takes_the_question_back(
    world: World, settle: Any
) -> None:
    org = await world.org("Files gone")
    kim = await client(world, org)
    kept = {}
    for name in ("unshared", "deleted", "newer"):
        file = await world.file(org, org.owner, f"{name}.txt", name.encode())
        await world.scanned()
        kept[name] = (file, await wanted(org, file_id=file["id"], file_version=1))
    await ask(org, org.owner, f"/files/{kept['unshared'][0]['id']}/versions/1/unshare",
              method="POST")  # fmt: skip
    await ask(org, org.owner, f"/files/{kept['deleted'][0]['id']}", 204, method="DELETE")
    # A newer version changes nothing about the one that was asked about
    file, asked = kept["newer"]
    await world.file(org, org.owner, "newer.txt", b"2", file_id=file["id"])
    await world.scanned()
    refused = await wanted(org, 409, file_id=file["id"], file_version=2)
    assert refused["code"] == "already_asked"
    assert (await ask(org, org.owner, f"/files/{file['id']}"))["shared"] == 1
    await settle()
    assert {r["title"]: r["state"] for r in await rounds(org)} == {
        "unshared.txt": "withdrawn", "deleted.txt": "withdrawn", "newer.txt": "asked",
    }  # fmt: skip
    await answer(org, kim, asked, "approved")


async def test_what_cannot_be_asked(world: World) -> None:
    org = await world.org("Refused")
    mark = await new_task(org, title="Launch", milestone=True)
    assert (await wanted(org, 409, task_id=mark["id"]))["code"] == "no_clients"
    assert not (await now(org, mark))["client_visible"], "refused, so nothing was shared"
    kim = await client(world, org)
    task = await new_task(org)
    assert (await wanted(org, 422, task_id=task["id"]))["code"] == "not_a_milestone"
    file = await world.file(org, org.owner, "Early.txt", b"1")
    assert (await wanted(org, 409, file_id=file["id"], file_version=1))["code"] == "not_ready"
    await wanted(org, 422, task_id=mark["id"], file_id=file["id"], file_version=1)
    await wanted(org, 422, file_id=file["id"])
    asked = await wanted(org, task_id=mark["id"])
    assert (await wanted(org, 409, task_id=mark["id"]))["code"] == "already_asked"
    helper = await world.join(org, project_role="contributor")
    await wanted(org, 403, who=helper, task_id=mark["id"])
    path = f"{org.path}/projects/{org.project['id']}"
    assert (await org.owner.http.post(f"{path}/archive")).status_code in (200, 204)
    assert (await answer(org, kim, asked, "approved", 409))["code"] == "project_archived"


async def test_a_decision_can_never_be_altered(world: World) -> None:
    """Not by a mistake in the application either: the database refuses."""
    org = await world.org("On record")
    kim = await client(world, org)
    mark = await new_task(org, title="Launch", milestone=True)
    asked = await wanted(org, task_id=mark["id"])
    which = {"org": org.id, "id": UUID(asked["id"])}
    where = "WHERE org_id = :org AND approval_id = :id"

    async def attempt(sql: str) -> str:
        with pytest.raises(DBAPIError) as e:
            async with world.run.db.transaction(Module.COLLABORATION, org_id=org.id) as tx:
                await tx.run(sql, **which)
        return str(e.value)

    # What they were asked cannot change either, while they think about it
    assert "permission denied" in await attempt(
        f"UPDATE collaboration.approval_round SET title = 'Other' {where}"
    )
    await answer(org, kim, asked, "approved")
    assert "cannot be changed" in await attempt(
        f"UPDATE collaboration.approval_round SET reason = 'Other' {where}"
    )
    assert "permission denied" in await attempt(f"DELETE FROM collaboration.approval_round {where}")


async def test_taking_it_back(world: World, settle: Any) -> None:
    org = await world.org("Taken back")
    kim = await client(world, org)
    mark = await new_task(org, title="Launch", milestone=True)
    asked = await wanted(org, task_id=mark["id"])
    await answer(org, kim, asked, "approved")
    await wanted(org, task_id=mark["id"], note="By mistake")
    path = f"/approvals/{asked['id']}/withdraw"
    back = await ask(org, org.owner, path, method="POST")
    # What they had said before still stands
    assert (back["state"], back["rounds"][0]["state"]) == ("approved", "withdrawn")
    assert (await ask(org, org.owner, path, 409, method="POST"))["code"] == "nothing_open"
    await settle()
    assert (await now(org, mark))["approval"] == "approved"


async def test_what_a_client_decided_on_stays(
    world: World, db: Database, relay_engine: AsyncEngine, settle: Any
) -> None:
    org = await world.org("On record")
    kim = await client(world, org)
    task = await new_task(org, title="Design")
    decided = await world.file(org, org.owner, "Plan.txt", b"One", task_id=task["id"])
    loose = await world.file(org, org.owner, "Sketch.txt", b"Two", task_id=task["id"])
    await world.scanned()
    asked = await wanted(org, file_id=decided["id"], file_version=1)
    await answer(org, kim, asked, "approved")
    path = f"/files/{decided['id']}"
    assert (await ask(org, org.owner, path, 409, method="DELETE"))["code"] == "on_record"
    # Not by way of its task either. It goes on in the library
    await ask(org, org.owner, f"/tasks/{task['id']}", 204, method="DELETE")
    await purge(world, relay_engine, db, org, "task")
    kept = await ask(org, org.owner, path)
    assert (kept["task_id"], kept["latest"]["number"]) == (None, 1)
    await ask(org, org.owner, f"/files/{loose['id']}", 404)


async def test_an_old_event_does_not_undo_a_newer_answer(
    world: World, db: Database, relay_engine: AsyncEngine, settle: Any
) -> None:
    """What the task says comes from the record, not from the event that said to look."""
    org = await world.org("Late")
    kim = await client(world, org)
    mark = await new_task(org, title="Launch", milestone=True)
    asked = await wanted(org, task_id=mark["id"])
    await answer(org, kim, asked, "approved")
    await settle()
    reader = ApprovedMilestones(relay_engine, db)
    reader.runtime = world.run
    async with db.transaction(Module.WORK, org_id=org.id) as tx:
        late = Envelope(
            id=uuid7(), source="test", type=APPROVAL_REQUESTED.name, subject=asked["id"],
            time=datetime.now(UTC).isoformat(), orgid=org.id, partitionkey=org.project["id"],
            sequence=1, cellid=1, actorid=None,
            data={"about": "task", "about_id": mark["id"], "standing": "asked"},
        )  # fmt: skip
        await reader.handle(tx, late)
    assert (await now(org, mark))["approval"] == "approved"


async def test_undoing_a_move_brings_the_gate_back(world: World, settle: Any) -> None:
    org = await world.org("Gate back")
    kim = await client(world, org)
    done = next(s["id"] for s in org.project["statuses"] if s["category"] == "done")
    said, open_ = [await new_task(org, title=t, milestone=True) for t in ("Said", "Open")]
    for m in (said, open_):
        assert (await change(org, org.owner, m, 1, needs_approval=True)).status_code == 200
    await answer(org, kim, await wanted(org, task_id=said["id"]), "approved")
    await wanted(org, task_id=open_["id"])
    await settle()
    to = await project_of(org, "Next")
    going = [await now(org, m) for m in (said, open_)]
    out = await bulk(org, "move", going, to_project_id=to["id"])
    assert out["tasks"] == 2
    await settle()
    await undo(org, out["id"])
    await settle()
    a, b = await now(org, said), await now(org, open_)
    assert (a["needs_approval"], a["approval"]) == (True, "approved")
    assert (b["needs_approval"], b["client_visible"]) == (True, False)
    assert b["approval"] in (None, "withdrawn")
    r = await change(org, org.owner, b, b["version"], status_id=done)
    assert (r.status_code, r.json()["code"]) == (409, "approval_needed"), r.text
    r = await change(org, org.owner, a, a["version"], status_id=done)
    assert r.status_code == 200, r.text
