"""CLI-4, 5 and 8, and the gate of the phase: a test on every field that the portal returns."""

import re
from typing import Any

from tests.test_approvals import answer, client, wanted
from tests.test_bulk import bulk, now, project_of
from tests.test_comments import say, threads
from tests.test_files import ask
from tests.test_time import approved
from tests.test_work import change, new_task
from tests.world import Org, Person, World, said

# Every field clients get, wherever it is in an answer. Whoever adds one decides that clients may
# know it: no comment of the team, no hour, rate, cost, margin, status name, owner or description
FIELDS = {
    "": {"id", "name", "client", "lead", "status", "start_on", "due_on", "archived", "shared",
         "shared_done", "waiting", "organization", "acting", "items", "files", "approvals"},
    "items": {"id", "title", "milestone", "start_on", "due_on", "stage", "note",
              "waits_for_client", "needs_approval", "approval"},
    "files": {"id", "number", "name", "size", "shared_at", "pictures"},
    "approvals": {"id", "about", "about_id", "state", "rounds"},
    "approvals.rounds": {"number", "file_version", "can_open", "title", "due_on", "note",
                         "wanted_by", "asked_by", "asked_at", "decision", "decided_by",
                         "decided_at", "reason"},
}  # fmt: skip
COMMENT = {
    "id", "author", "author_id", "by_client", "body", "named", "created_at", "edited_at", "version",
    "may_edit",
}  # fmt: skip


def fields(answer: Any, at: str = "") -> dict[str, set[str]]:
    out: dict[str, set[str]] = {}
    for part in answer if isinstance(answer, list) else [answer]:
        if not isinstance(part, dict):
            continue
        out.setdefault(at, set()).update(part)
        for key, value in part.items():
            for where, names in fields(value, f"{at}.{key}".strip(".")).items():
                out.setdefault(where, set()).update(names)
    return out


async def portal(org: Org, who: Person, want: int = 200, path: str = "") -> Any:
    return await ask(org, who, f"/portal/projects/{org.project['id']}{path}", want)


async def full(world: World, name: str) -> tuple[Org, Person, dict[str, Any]]:
    """A project with something internal in every place there is. All of it says SECRET."""
    org = await world.org(name)
    await world.throw_away(org)
    kim = await client(world, org, "Kim")
    project = f"{org.path}/projects/{org.project['id']}"
    lead = org.owner
    now_ = (await lead.http.get(project)).json()
    r = await lead.http.patch(
        project, headers={"If-Match": f'"{now_["version"]}"'},
        json={"name": "Garden", "client_id": org.client["id"],
              "description": "SECRET description"},
    )  # fmt: skip
    assert r.status_code == 200, r.text
    r = await lead.http.post(
        f"{project}/updates", json={"health": "off_track", "reason": "SECRET trouble"}
    )
    assert r.status_code == 201, r.text
    r = await lead.http.post(f"{project}/statuses", json={"name": "SECRET", "category": "active"})
    status = r.json()["id"]
    shared = await new_task(
        org, title="Paths", description=said("SECRET plan"), status_id=status, estimate_secs=7770,
        label_ids=[org.label["id"]], due_on="2026-05-04", owner_id=str(lead.id),
    )  # fmt: skip
    r = await change(
        org, lead, shared, 1, client_visible=True, client_note="On its way", waits_for_client=True
    )
    assert r.status_code == 200, r.text
    await new_task(org, title="SECRET task", milestone=True)
    await approved(org, lead, seconds=5550, note="SECRET hours")
    await say(org, lead, said("SECRET talk"), task_id=shared["id"])
    await say(org, lead, said("Good news"), task_id=shared["id"], audience="client")
    file = await world.file(org, lead, "Drawing.txt", b"Shared")
    await world.scanned()
    await wanted(org, file_id=file["id"], file_version=1, note="Please look")
    await world.file(org, lead, "SECRET drawing.txt", b"SECRET", file_id=file["id"])
    await world.file(org, lead, "SECRET list.txt", b"SECRET")
    await world.scanned()
    return org, kim, {"task": shared, "file": file}


async def test_every_field(world: World) -> None:
    org, kim, made = await full(world, "Every field")
    view = await portal(org, kim)
    assert fields(view) == FIELDS
    talk = [
        await portal(org, kim, path="/comments"),
        await portal(org, kim, path=f"/comments?task_id={made['task']['id']}"),
        await portal(org, kim, path=f"/comments?file_id={made['file']['id']}"),
    ]
    for page in talk:
        for thread in page["items"]:
            assert set(thread) == COMMENT | {"replies"}
    answers = [view, *talk, await ask(org, kim, "/portal/projects")]
    # Without the ids: one of a few thousand has such a number in it by chance
    text = re.sub(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}", "", str(answers))
    # Names of everything internal, hours, rates, costs, estimates and labels
    for hidden in ("SECRET", "987654", "12345", "5550", "7770", "Hidden cost", "Hidden label",
                   "Hidden cause", "Hidden series", "WEB", "off_track", "estimate", "amount",
                   "Secret Contact"):  # fmt: skip
        assert hidden not in text, hidden
    # What they are meant to see is there
    assert [(i["title"], i["stage"], i["note"]) for i in view["items"] if i["title"] == "Paths"] \
        == [("Paths", "going_on", "On its way")]  # fmt: skip
    assert {f["name"]: f["number"] for f in view["files"]} == {
        "Drawing.txt": 1, "Hidden plan.txt": 1,
    }  # fmt: skip
    assert (view["shared"], view["shared_done"], view["waiting"]) == (2, 0, 3)
    assert [t["body"] for t in talk[1]["items"]] == [said("Good news")]


async def test_a_lead_sees_exactly_what_the_client_sees(world: World) -> None:
    org, kim, made = await full(world, "Preview")
    paths = ("", "/comments", f"/comments?task_id={made['task']['id']}")
    for path in paths:
        theirs, preview = await portal(org, kim, path=path), await portal(org, org.owner, path=path)
        if not path:
            assert (theirs.pop("acting"), preview.pop("acting")) == (True, False)
        assert theirs == preview, path


async def test_clients_open_nothing_else(world: World) -> None:
    org, kim, made = await full(world, "Doors")
    file, versions = made["file"]["id"], "/versions/{}/link"
    link = await portal(org, kim, path=f"/files/{file}{versions.format(1)}")
    assert link["name"] == "Drawing.txt"
    await portal(org, kim, 404, f"/files/{file}{versions.format(2)}")
    await portal(org, kim, 404, f"/files/{org.file['id']}{versions.format(1)}")
    await portal(org, kim, 404, f"/comments?file_id={org.file['id']}")
    await portal(org, kim, 404, f"/comments?task_id={org.task['id']}")
    # Nor by the ways of the team
    project = org.project["id"]
    for path in (
        f"/projects/{project}", f"/projects/{project}/approvals", f"/projects/{project}/clients",
        f"/tasks/{made['task']['id']}", f"/tasks?project_id={project}", f"/files/{file}",
        f"/files/{file}/versions/1/link", f"/comments?task_id={made['task']['id']}",
        f"/projects/{project}/activity", f"/projects/{project}/budget", "/members",
        f"/clients/{org.client['id']}", "/search/projects?q=paths", "/search/tasks?q=paths",
        "/search/comments?q=paths",
    ):  # fmt: skip
        await ask(org, kim, path, 404)
    # Not even the list knows a project they were taken off
    path = f"{org.path}/projects/{project}/members/{kim.id}"
    assert (await org.owner.http.delete(path)).status_code == 204
    await portal(org, kim, 404)
    assert (await ask(org, kim, "/portal/projects"))["items"] == []


async def test_talking_with_the_client(world: World) -> None:
    org, kim, made = await full(world, "Talking")
    path, task = f"/portal/projects/{org.project['id']}/comments", made["task"]["id"]

    async def says(want: int = 201, **body: Any) -> Any:
        return await ask(org, kim, path, want, method="POST", json=body)

    mine = await says(body=said("When?"), task_id=task)
    assert (mine["author"], mine["by_client"], mine["may_edit"]) == ("Kim", True, True)
    seen = (await threads(org, org.owner, task_id=task))["items"]
    top = next(t for t in seen if t["id"] == mine["id"])
    assert (top["audience"], top["author"]) == ("client", "Kim")
    await say(org, org.owner, said("Soon"), reply_to=mine["id"])
    page = await portal(org, kim, path=f"/comments?task_id={task}")
    assert [(t["by_client"], [r["body"] for r in t["replies"]]) for t in page["items"]] == [
        (True, [said("Soon")]), (False, []),
    ]  # fmt: skip
    # Not into what the team says among itself, not by name, and not into the words of others
    inside = next(t for t in seen if t["audience"] == "internal")
    await says(404, body=said("Hm"), reply_to=inside["id"])
    await says(422, body=said("Hi ", org.owner))
    theirs = next(t for t in page["items"] if not t["by_client"])
    headers = {"If-Match": '"1"'}
    await ask(org, kim, f"{path}/{theirs['id']}", 403, method="PATCH",
              json={"body": said("No")}, headers=headers)  # fmt: skip
    new = await ask(org, kim, f"{path}/{mine['id']}", method="PATCH",
                    json={"body": said("When exactly?")}, headers=headers)  # fmt: skip
    assert new["version"] == 2
    await ask(org, kim, f"{path}/{mine['id']}", 412, method="PATCH",
              json={"body": said("Now")}, headers=headers)  # fmt: skip
    await ask(org, kim, f"{path}/{mine['id']}", 204, method="DELETE")
    # The same things on something that is no longer shared
    at = (await ask(org, org.owner, f"/tasks/{task}"))["version"]
    r = await change(org, org.owner, made["task"], at, client_visible=False)
    assert r.status_code == 200, r.text
    await says(404, body=said("Still there?"), task_id=task)


async def test_what_was_decided_stays_to_be_seen(world: World) -> None:
    org, kim, made = await full(world, "Decided")
    [asked] = [a for a in (await portal(org, kim))["approvals"] if a["about"] == "file"]
    await answer(org, kim, asked, "changes_requested", reason="Wider")
    file = made["file"]["id"]
    await wanted(org, file_id=file, file_version=2)
    [after] = [a for a in (await portal(org, kim))["approvals"] if a["about"] == "file"]
    assert [(r["file_version"], r["can_open"], r["decision"]) for r in after["rounds"]] == [
        (2, True, None), (1, True, "changes_requested"),
    ]  # fmt: skip
    await ask(org, org.owner, f"/files/{file}/versions/1/unshare", method="POST")
    [after] = [a for a in (await portal(org, kim))["approvals"] if a["about"] == "file"]
    assert [r["can_open"] for r in after["rounds"]] == [True, False]


async def test_talk_stays_with_the_clients_it_was_for(world: World) -> None:
    """A task that moved and is shared again there, before its comments have followed it."""
    org = await world.org("Two firms")
    task = await new_task(org, title="Paths")
    await say(org, org.owner, said("Your price"), task_id=task["id"], audience="client")
    to = await project_of(org, "Other firm")
    assert (await bulk(org, "move", [task], to_project_id=to["id"]))["tasks"] == 1
    here = await now(org, task)
    r = await change(org, org.owner, here, here["version"], client_visible=True)
    assert r.status_code == 200, r.text
    path = f"/portal/projects/{to['id']}/comments?task_id={task['id']}"
    assert (await ask(org, org.owner, path))["items"] == []
