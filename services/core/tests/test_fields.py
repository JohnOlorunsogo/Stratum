"""TSK-6: fields that a project adds to its tasks."""

import csv
import io
import json
import zipfile
from typing import Any
from uuid import uuid7

import pytest

from tests.test_work import change, new_task
from tests.world import Org, Person, World


def at(org: Org, path: str = "") -> str:
    return f"{org.path}/projects/{org.project['id']}/fields{path}"


async def add(org: Org, name: str, kind: str, **more: Any) -> dict[str, Any]:
    r = await org.owner.http.post(at(org), json={"name": name, "kind": kind, **more})
    assert r.status_code == 201, r.text
    return dict(r.json())


async def edit(org: Org, field: dict[str, Any], who: Person | None = None, **body: Any) -> Any:
    return await (who or org.owner).http.put(
        at(org, f"/{field['id']}"),
        json={"name": field["name"], **body},
        headers={"If-Match": f'"{field["version"]}"'},
    )


async def read(org: Org, task: dict[str, Any]) -> dict[str, Any]:
    return dict((await org.owner.http.get(f"{org.path}/tasks/{task['id']}")).json())


async def past(org: Org, task: dict[str, Any]) -> list[tuple[str, Any, Any]]:
    r = await org.owner.http.get(f"{org.path}/tasks/{task['id']}/history")
    return [
        (c["before"]["field"]["name"], c["before"]["value"], c["after"]["value"])
        for c in r.json()["items"]
        if c["field"] == "custom"
    ]


async def test_every_kind_of_field(world: World) -> None:
    org = await world.org("Kinds")
    phase = await add(org, "Phase", "choice", choices=["Draft", "Final"])
    draft, final = phase["choices"]
    await world.join(org, project_role="contributor")
    good: list[tuple[dict[str, Any], Any, list[Any]]] = [
        (await add(org, "Reference", "text"), "PO 12", [12, "x" * 2001, "", "  "]),
        (await add(org, "Pages", "number"), 12.5, ["12", 10**16, True, "nan"]),
        (await add(org, "Fee", "money", currency="EUR"), 1050, [10.5, "1050", -(10**16)]),
        (await add(org, "Review", "date"), "2026-02-28", ["2026-02-30", "28/02/2026", 20260228]),
        (await add(org, "Checker", "person"), str(org.owner.id),
         [str(org.member.id), str(uuid7()), "Pat"]),
        (phase, final["id"], ["Final", str(uuid7())]),
        (await add(org, "Brief", "link"), "https://example.test/a",
         ["javascript:alert(1)", "example.test", 5]),
    ]  # fmt: skip
    task = org.task
    for field, value, wrong in good:
        for bad in wrong:
            r = await change(org, org.owner, task, task["version"], custom={field["id"]: bad})
            assert r.status_code == 422, (field["name"], bad)
        r = await change(org, org.owner, task, task["version"], custom={field["id"]: value})
        assert r.status_code == 200, r.text
        task = r.json()
    want = {f["id"]: v for f, v, _ in good}
    assert (await read(org, task))["custom"] == want
    listed = await org.owner.http.get(
        f"{org.path}/tasks", params={"project_id": task["project_id"]}
    )
    assert listed.json()["items"][0]["custom"] == want
    # A choice keeps its name in the history
    assert ("Phase", None, final) in await past(org, task)

    # One goes, the others stay
    r = await change(org, org.owner, task, task["version"], custom={phase["id"]: None})
    assert r.json()["custom"] == {k: v for k, v in want.items() if k != phase["id"]}
    # The same again is no change
    again = await change(org, org.owner, r.json(), r.json()["version"], custom={phase["id"]: None})
    assert again.json()["version"] == r.json()["version"]
    made = await new_task(org, custom={phase["id"]: draft["id"], good[0][0]["id"]: None})
    assert made["custom"] == {phase["id"]: draft["id"]}


@pytest.mark.parametrize(
    "bad",
    [
        {"name": "", "kind": "text"},
        {"name": "Fee", "kind": "money"},
        {"name": "Fee", "kind": "money", "currency": "euro"},
        {"name": "Fee", "kind": "number", "currency": "EUR"},
        {"name": "Phase", "kind": "choice"},
        {"name": "Phase", "kind": "choice", "choices": ["Same", "same"]},
        {"name": "Phase", "kind": "text", "choices": ["One"]},
        {"name": "Sum", "kind": "formula"},
    ],
)
async def test_a_field_that_makes_no_sense(world: World, bad: dict[str, Any]) -> None:
    org = await world.org("Nonsense")
    assert (await org.owner.http.post(at(org), json=bad)).status_code == 422


async def test_only_leads_keep_the_fields(world: World) -> None:
    org = await world.org("Keepers")
    contributor = await world.join(org, project_role="contributor")
    manager = await world.join(org, project_role="manager")
    for who, status in ((org.member, 404), (org.viewer, 403), (contributor, 403), (manager, 403)):
        r = await who.http.post(at(org), json={"name": "Mine", "kind": "text"})
        assert r.status_code == status
        assert (await edit(org, org.extra, who)).status_code == status
        assert (await who.http.delete(at(org, f"/{org.extra['id']}"))).status_code == status
    # Whoever may edit a task may fill them in
    value = {org.extra["id"]: "Filled"}
    assert (await change(org, contributor, org.task, 1, custom=value)).status_code == 403
    mine = await new_task(org, owner_id=str(contributor.id))
    assert (await change(org, contributor, mine, 1, custom=value)).status_code == 200
    assert (await change(org, org.viewer, mine, 2, custom=value)).status_code == 403


async def test_a_field_changes_its_name_and_choices(world: World) -> None:
    org = await world.org("Changing")
    phase = await add(org, "Phase", "choice", choices=["Draft", "Final"])
    r = await org.owner.http.post(at(org), json={"name": "PHASE", "kind": "text"})
    assert (r.status_code, r.json()["code"]) == (409, "field_taken")
    draft, final = phase["choices"]
    one = await new_task(org, title="One", custom={phase["id"]: draft["id"]})
    two = await new_task(org, title="Two", custom={phase["id"]: final["id"]})

    # Draft goes, Final gets another name, and Sent is new
    choices = [{"name": "Sent"}, {"id": final["id"], "name": "Approved"}]
    r = await edit(org, phase, name="Stage", choices=choices)
    assert r.status_code == 200, r.text
    new = r.json()
    assert (new["name"], [c["name"] for c in new["choices"]]) == ("Stage", ["Sent", "Approved"])
    assert new["choices"][1]["id"] == final["id"]
    assert (await read(org, one))["custom"] == {}
    assert (await read(org, one))["version"] == 2
    assert await past(org, one) == [("Phase", draft, None)]
    assert (await read(org, two))["custom"] == {phase["id"]: final["id"]}

    # Someone who still has the old one on screen overwrites nothing
    r = await edit(org, phase, choices=[{"id": draft["id"], "name": "Draft"}])
    assert (r.status_code, r.json()["current"]["name"]) == (412, "Stage")
    r = await edit(org, new, choices=[{"id": str(uuid7()), "name": "Odd"}])
    assert (r.status_code, r.json()["code"]) == (422, "unknown_choice")
    r = await edit(org, org.extra, choices=[{"name": "Odd"}])
    assert (r.status_code, r.json()["code"]) == (422, "no_choices")


async def test_removing_a_field_leaves_its_values_in_the_history(world: World) -> None:
    org = await world.org("Removing")
    pages = await add(org, "Pages", "number")
    task = await new_task(org, custom={pages["id"]: 12, org.extra["id"]: "Stays"})
    assert (await org.owner.http.delete(at(org, f"/{pages['id']}"))).status_code == 204
    now = await read(org, task)
    assert now["custom"] == {org.extra["id"]: "Stays"}
    assert await past(org, task) == [("Pages", 12, None)]
    r = await change(org, org.owner, now, now["version"], custom={pages["id"]: 13})
    assert (r.status_code, r.json()["code"]) == (422, "unknown_field")
    view = await org.owner.http.get(f"{org.path}/projects/{org.project['id']}")
    assert [f["name"] for f in view.json()["fields"]] == ["Hidden field"]


async def test_a_field_of_another_project_is_unknown(world: World) -> None:
    org = await world.org("Elsewhere")
    r = await org.owner.http.post(f"{org.path}/projects", json={"name": "Other", "code": "OTH"})
    other = await org.owner.http.post(
        f"{org.path}/projects/{r.json()['id']}/fields", json={"name": "Secret", "kind": "text"}
    )
    theirs = other.json()
    r = await change(org, org.owner, org.task, 1, custom={theirs["id"]: "x"})
    assert (r.status_code, r.json()["code"]) == (422, "unknown_field")
    assert (await edit(org, theirs)).status_code == 404
    assert (await org.owner.http.delete(at(org, f"/{theirs['id']}"))).status_code == 404


async def test_fields_leave_with_the_project(world: World) -> None:
    org = await world.org("Leaving")
    fee = await add(org, "Fee", "money", currency="JPY")
    phase = await add(org, "Phase", "choice", choices=["=Draft"])
    checker = await add(org, "Checker", "person")
    task = await new_task(org, custom={fee["id"]: 1050})
    who = {phase["id"]: phase["choices"][0]["id"], checker["id"]: str(org.owner.id)}
    assert (await change(org, org.owner, task, 1, custom=who)).status_code == 200
    r = await org.owner.http.post(f"{org.path}/projects/{org.project['id']}/export")
    z = zipfile.ZipFile(io.BytesIO(r.content))
    row = list(csv.DictReader(io.StringIO(z.read("tasks.csv").decode())))[1]
    assert (row["Fee (JPY)"], row["Phase"], row["Checker"]) == ("1050", "'=Draft", "Leaving-owner")
    said = [h["after"] for h in csv.DictReader(io.StringIO(z.read("history.csv").decode()))]
    assert {"Phase: =Draft", "Checker: Leaving-owner"} <= set(said)
    assert json.loads(z.read("project.json"))["tasks"][1]["custom"][fee["id"]] == 1050
