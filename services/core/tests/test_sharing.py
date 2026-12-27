"""CLI-3: nothing is shared by itself, and what is shared is exactly what someone chose."""

from typing import Any

import pytest

from core.kit.db import Database
from tests.test_bulk import bulk, now, past, project_of, undo, why
from tests.test_files import ask
from tests.test_work import change, new_task
from tests.world import World, audited


async def test_a_task_starts_internal(world: World) -> None:
    org = await world.org("Sharing")
    task = await new_task(org, title="Home page")
    assert (task["client_visible"], task["client_note"]) == (False, None)
    r = await change(org, org.owner, task, 1, client_visible=True, client_note="  Nearly there  ")
    assert r.status_code == 200, r.text
    assert (r.json()["client_visible"], r.json()["client_note"]) == (True, "Nearly there")
    facts = [e["data"] for a, e in await audited(world, org) if a == "item.shared"]
    assert [f["detail"] for f in facts] == [{"project": org.project["id"]}]
    # The words of the note are in the history of the task, and never in an event
    assert ("client_note", None, "Nearly there") in await past(org, task)
    assert "Nearly" not in str(facts)


@pytest.mark.parametrize("role", ["contributor", "manager"])
async def test_who_decides_what_clients_see(world: World, role: str) -> None:
    org = await world.org("Deciding")
    who = await world.join(org, project_role=role)
    task = await new_task(org, owner_id=str(who.id))
    want = 200 if role == "manager" else 403
    for values in ({"client_visible": True}, {"client_note": "Hello"}):
        version = (await now(org, task))["version"]
        r = await change(org, who, task, version, **values)
        assert r.status_code == want, r.text
    # Neither by the way round of many tasks at once
    another = await new_task(org, owner_id=str(who.id))
    out = await bulk(org, "edit", [another], who=who, values={"client_visible": True})
    assert (out["tasks"], list(why(out).values())) == (
        (1, []) if role == "manager" else (0, ["not_allowed"])
    )


async def test_it_is_their_turn_only_while_shared(world: World) -> None:
    org = await world.org("Turns")
    task = await new_task(org)
    r = await change(org, org.owner, task, 1, waits_for_client=True)
    assert (r.status_code, r.json()["code"]) == (422, "not_shared")
    r = await change(org, org.owner, task, 1, waits_for_client=True, client_visible=True)
    assert r.json()["waits_for_client"]
    r = await change(org, org.owner, task, 2, client_visible=False)
    assert not r.json()["waits_for_client"]
    assert ("waits_for_client", True, False) in await past(org, task)
    r = await change(org, org.owner, task, 3, needs_approval=True)
    assert (r.status_code, r.json()["code"]) == (422, "not_a_milestone")


async def test_a_milestone_waits_for_approval(world: World) -> None:
    org = await world.org("Milestones")
    done = next(s["id"] for s in org.project["statuses"] if s["category"] == "done")
    task = await new_task(org, title="Launch", milestone=True)
    r = await change(org, org.owner, task, 1, needs_approval=True)
    assert r.status_code == 200, r.text
    r = await change(org, org.owner, task, 2, status_id=done)
    assert (r.status_code, r.json()["code"]) == (409, "approval_needed")
    out = await bulk(org, "edit", [await now(org, task)], values={"status_id": done})
    assert list(why(out).values()) == ["approval_needed"]
    # Without the need for it, nothing is in the way. That is a decision too, and it is on record
    r = await change(org, org.owner, task, 2, needs_approval=False, status_id=done)
    assert r.status_code == 200, r.text
    r = await change(org, org.owner, task, 3, needs_approval=True)
    assert (r.status_code, r.json()["code"]) == (409, "approval_needed")


async def test_removing_a_status_is_no_way_around_it(world: World) -> None:
    org = await world.org("Around")
    status = {s["category"]: s["id"] for s in org.project["statuses"]}
    task = await new_task(org, title="Launch", milestone=True, status_id=status["active"])
    assert (await change(org, org.owner, task, 1, needs_approval=True)).status_code == 200
    path = f"{org.path}/projects/{org.project['id']}/statuses/{status['active']}"
    r = await org.owner.http.delete(path, params={"move_to": status["done"]})
    assert (r.status_code, r.json()["code"]) == (409, "approval_needed")
    r = await org.owner.http.delete(path, params={"move_to": status["ready"]})
    assert r.status_code == 204, r.text


@pytest.mark.parametrize("how", ["move", "copy"])
async def test_another_project_has_other_clients(world: World, how: str) -> None:
    org = await world.org("Moving on")
    task = await new_task(org, title="Launch", milestone=True)
    r = await change(
        org, org.owner, task, 1, client_visible=True, client_note="Soon", waits_for_client=True,
        needs_approval=True,
    )  # fmt: skip
    assert r.status_code == 200, r.text
    to = await project_of(org, "Next")
    out = await bulk(org, how, [r.json()], to_project_id=to["id"])
    assert out["tasks"] == 1
    r = await org.owner.http.get(f"{org.path}/tasks", params={"project_id": to["id"]})
    [there] = r.json()["items"]
    fields = ("client_visible", "client_note", "waits_for_client", "needs_approval", "approval")
    assert [there[f] for f in fields] == [False, None, False, False, None]
    if how == "move":
        assert ("client_visible", True, False) in await past(org, task)
        # Undoing brings it back, but it does not share anything by itself
        await undo(org, out["id"])
        assert not (await now(org, task))["client_visible"]


async def test_exactly_one_version_of_a_file(world: World, db: Database) -> None:
    org = await world.org("Versions")
    lead = org.owner
    file = await world.file(org, lead, "Plan.txt", b"One")
    path = f"/files/{file['id']}/versions/1"
    early = await ask(org, lead, f"{path}/share", 409, method="POST")
    assert early["code"] == "not_ready"
    await world.scanned()
    shared = await ask(org, lead, f"{path}/share", method="POST")
    assert (shared["shared"], shared["current"]) == (1, 1)
    # Again changes nothing
    again = await ask(org, lead, f"{path}/share", method="POST")
    assert again["version"] == shared["version"]
    await world.file(org, lead, "Plan.txt", b"Two, with a secret", file_id=file["id"])
    await world.scanned()
    now_ = await ask(org, lead, f"/files/{file['id']}")
    assert (now_["shared"], now_["current"]) == (1, 2), "a new version stays internal"
    await ask(org, lead, f"/files/{file['id']}/versions/9/share", 404, method="POST")
    back = await ask(org, lead, f"{path}/unshare", method="POST")
    assert back["shared"] is None
    said = [(a, e["data"]["detail"]["version"]) for a, e in await audited(world, org)
            if a.startswith("item.")]  # fmt: skip
    assert said == [("item.shared", "1"), ("item.unshared", "1")]


async def test_a_receipt_is_never_shared(world: World) -> None:
    org = await world.org("Receipts")
    r = await org.owner.http.post(
        f"{org.path}/uploads",
        json={"project_id": org.project["id"], "purpose": "receipt", "name": "Lunch.txt",
              "size": 5},
    )  # fmt: skip
    assert r.status_code == 201, r.text
    await world.send(r.json(), b"Lunch")
    made: Any = await ask(org, org.owner, f"/uploads/{r.json()['id']}/complete", method="POST")
    await world.scanned()
    no = await ask(org, org.owner, f"/files/{made['id']}/versions/1/share", 409, method="POST")
    assert no["code"] == "receipt"
