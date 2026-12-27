"""INT-1: tasks from a spreadsheet."""

import asyncio
import csv
import io
import time
import zipfile
from typing import Any
from uuid import uuid7

import pytest

from tests.test_bulk import listed, past, project_of
from tests.test_fields import add as add_field
from tests.test_work import new_task
from tests.world import Org, Person, World


def sheet(*rows: tuple[Any, ...], separator: str = ",") -> str:
    out = io.StringIO()
    csv.writer(out, delimiter=separator).writerows(rows)
    return out.getvalue()


async def check(
    org: Org, raw: str, who: Person | None = None, status: int = 200, **body: Any
) -> dict[str, Any]:
    r = await (who or org.owner).http.post(f"{org.path}/imports/check", json={"csv": raw} | body)
    assert r.status_code == status, r.text
    return dict(r.json())


async def bring_in(
    org: Org, raw: str, plan: str | None, who: Person | None = None, status: int = 201, **body: Any
) -> dict[str, Any]:
    r = await (who or org.owner).http.post(
        f"{org.path}/imports", json={"csv": raw, "plan": plan} | body
    )
    assert r.status_code == status, r.text
    return dict(r.json())


def said(seen: dict[str, Any]) -> list[tuple[int | None, str | None]]:
    return [(t["row"], t["column"]) for t in seen["troubles"]]


async def test_a_file_into_one_project(world: World) -> None:
    org = await world.org("Import")
    helper = await world.join(org, project_role="contributor")
    here = {"project_id": org.project["id"]}
    pages = await add_field(org, "Pages", "number")
    cost = await add_field(org, "Cost", "money", currency="EUR")
    phase = await add_field(org, "Phase", "choice", choices=["Draft", "Final"])
    raw = sheet(
        ("Task name", "Assignee", "Followers", "State", "Priority", "Start date", "Deadline",
         "Hours", "Tags", "Notes", "Parent task", "Pages", "Cost (EUR)", "phase", "Unknown"),
        ("Parent", helper.email.upper(), org.owner.email, "WIP", "Urgent", "01/05/2026",
         "31/05/2026", "1.5", "Hidden label, New one", "One\nTwo", "", "1,200", "1,234.50",
         "final", "x"),
        ("Child", "", "", "Done", "", "", "", "", "", "", "Parent", "", "", "", ""),
        ("", "", "", "", "", "", "", "", "", "", "", "", "", "", ""),
        ("'=SUM(1)", "", "", "", "", "", "", "", "", "", "", "", "", "", ""),
    )  # fmt: skip
    seen = await check(org, raw, **here)
    assert seen["troubles"] == []
    assert [c["to"] for c in seen["columns"]] == [
        "title", "owner", "contributors", "status", "priority", "start", "due", "estimate",
        "labels", "description", "parent", "field", "field", "field", None,
    ]  # fmt: skip
    assert seen["dates"] == "day_first"
    assert seen["words"] == [{"word": "WIP", "tasks": 1, "means": "In progress"}]
    assert (seen["tasks"], seen["projects"][0]["new_labels"]) == (3, ["New one"])
    assert [(r["row"], r["title"], r["parent"]) for r in seen["rows"]] == [
        (2, "Parent", None), (3, "Child", "Parent"), (5, "=SUM(1)", None),
    ]  # fmt: skip
    assert len(await listed(org)) == 1, "a check saves nothing"

    done = await bring_in(org, raw, seen["plan"], **here)
    assert (done["tasks"], done["projects"][0]["id"]) == (3, org.project["id"])
    first, parent, child, last = await listed(org)
    names = {s["id"]: s["name"] for s in org.project["statuses"]}
    assert [t["number"] for t in (first, parent, child, last)] == [1, 2, 3, 4]
    assert (names[parent["status_id"]], parent["priority"]) == ("In progress", 0)
    assert (parent["owner_id"], parent["contributor_ids"]) == (
        str(helper.id), [str(org.owner.id)],
    )  # fmt: skip
    assert (parent["start_on"], parent["due_on"], parent["estimate_secs"]) == (
        "2026-05-01", "2026-05-31", 5400,
    )  # fmt: skip
    assert len(parent["label_ids"]) == 2
    final = next(c["id"] for c in phase["choices"] if c["name"] == "Final")
    assert parent["custom"] == {pages["id"]: 1200, cost["id"]: 123450, phase["id"]: final}
    assert (child["parent_id"], names[child["status_id"]]) == (parent["id"], "Done")
    assert child["completed_at"]
    assert (last["title"], last["owner_id"]) == ("=SUM(1)", None)
    assert await past(org, parent) == [("created", None, None)]
    # The next one goes on from there
    assert (await new_task(org, title="After"))["number"] == 5


async def test_new_projects(world: World) -> None:
    org = await world.org("Several")
    member = await world.join(org)
    await project_of(org, "Closed")
    raw = sheet(
        ("Project", "Title", "Owner", "Budget line"),
        ("web", "Into the old one", "", ""),
        ("Spring campaign", "Poster", member.email, "A-1"),
        ("spring CAMPAIGN", "Flyer", "", ""),
        ("Closed", "Theirs has the same name", "", ""),
    )
    seen = await check(org, raw, member)
    # What they cannot open is as if it were not there, and so is its name
    assert [(p["id"], p["name"], p["tasks"]) for p in seen["projects"]] == [
        (None, "web", 1), (None, "Spring campaign", 2), (None, "Closed", 1),
    ]  # fmt: skip
    codes = [p["code"] for p in seen["projects"]]
    assert "WEB" not in codes
    assert seen["troubles"] == [], "a member may own tasks in a project of their own"
    columns = [{"to": c["to"], "field": c["field"]} for c in seen["columns"]]
    assert columns[3]["to"] is None
    columns[3] = {"to": "field", "field": "Budget line"}
    seen = await check(org, raw, member, columns=columns)
    done = await bring_in(org, raw, seen["plan"], member, columns=columns)
    campaign = done["projects"][1]
    r = await member.http.get(f"{org.path}/projects/{campaign['id']}")
    made = r.json()
    assert (made["visibility"], made["lead_id"]) == ("private", str(member.id))
    assert [f["name"] for f in made["fields"]] == ["Budget line"]
    r = await member.http.get(f"{org.path}/tasks", params={"project_id": campaign["id"]})
    poster, flyer = r.json()["items"]
    assert (poster["owner_id"], flyer["title"]) == (str(member.id), "Flyer")
    assert poster["custom"] == {made["fields"][0]["id"]: "A-1"}
    r = await org.owner.http.get(f"{org.path}/projects/{campaign['id']}")
    assert r.status_code == 404, "private, as it says"
    # The lead of the old one means that one
    seen = await check(org, sheet(("Project", "Title"), ("web", "A"), ("WEB", "B")))
    assert [(p["id"], p["tasks"]) for p in seen["projects"]] == [(org.project["id"], 2)]


async def test_every_problem_by_row(world: World) -> None:
    org = await world.org("Troubles")
    outsider = await world.join(org)
    await add_field(org, "Pages", "number")
    raw = sheet(
        ("Key", "Title", "Owner", "Status", "Priority", "Start", "Due", "Estimate", "Parent",
         "Pages", "Labels"),
        ("a", "", "", "", "", "", "", "", "", "", ""),
        ("b", "x" * 501, "", "", "", "", "", "", "", "", ""),
        ("c", "C", outsider.email, "", "", "", "", "", "", "", ""),
        ("d", "D", "nobody@else.test", "", "", "", "", "", "", "", ""),
        ("e", "E", "", "Blocked", "so-so", "", "", "", "", "", ""),
        ("f", "F", "", "", "", "2026-05-02", "2026-05-01", "2d", "", "many", ""),
        ("g", "G", "", "", "", "soon", "", "", "zzz", "", "y" * 51),
        ("h", "Same", "", "", "", "", "", "", "i", "", ""),
        ("i", "Same", "", "", "", "", "", "", "h", "", ""),
        ("j", "J", "", "", "", "", "", "", "Same", "", ""),
    )  # fmt: skip
    seen = await check(org, raw, project_id=org.project["id"])
    assert seen["plan"] is None
    assert said(seen) == [
        (None, None), (2, "Title"), (3, "Title"), (4, "Owner"), (5, "Owner"), (6, "Priority"),
        (7, "Due"), (7, "Estimate"), (7, "Pages"), (8, "Start"), (8, "Labels"), (8, "Parent"),
        (9, "Parent"), (10, "Parent"), (11, "Parent"),
    ]  # fmt: skip
    # The same words for someone who is elsewhere in the organization and someone who is nowhere
    owners = [t["says"] for t in seen["troubles"] if t["column"] == "Owner"]
    assert [w.split(" ", 1)[1] for w in owners] == ["is not on Website"] * 2
    assert seen["words"] == [{"word": "Blocked", "tasks": 1, "means": None}]
    assert seen["people_left_out"] == {outsider.email: 1, "nobody@else.test": 1}
    await bring_in(org, raw, "x" * 64, project_id=org.project["id"], status=409)
    assert len(await listed(org)) == 1
    # Some of it can be answered without touching the file
    fixed = {
        "project_id": org.project["id"], "leave_people_out": True,
        "statuses": {"blocked": "In progress"},
    }  # fmt: skip
    seen = await check(org, raw, **fixed)
    assert (4, "Owner") not in said(seen)
    assert (None, None) not in said(seen)
    assert seen["words"][0]["means"] == "In progress"


async def test_levels(world: World) -> None:
    org = await world.org("Levels")
    raw = sheet(
        ("Title", "Parent"), ("Leaf", "Third"), ("Third", "Second"), ("Second", "First one"),
        ("First one", ""),
    )  # fmt: skip
    seen = await check(org, raw, project_id=org.project["id"])
    assert said(seen) == [(2, "Parent")]
    raw = sheet(
        ("Title", "Parent"), ("Third", "Second"), ("Second", "First one"), ("First one", "")
    )
    seen = await check(org, raw, project_id=org.project["id"])
    await bring_in(org, raw, seen["plan"], project_id=org.project["id"])
    third, second, top = (await listed(org))[1:]
    assert (third["parent_id"], second["parent_id"]) == (second["id"], top["id"])


async def test_dates_that_could_be_read_both_ways(world: World) -> None:
    org = await world.org("Dates")
    here = {"project_id": org.project["id"]}
    for due, usual, given, read in (
        ("04/05/2030", "month_first", None, "2030-04-05"),
        ("04/05/2030", "month_first", "day_first", "2030-05-04"),
        ("31/05/2030", "month_first", None, "2030-05-31"),
    ):
        raw = sheet(("Title", "Due"), ("A", due))
        seen = await check(org, raw, usual_dates=usual, dates=given, **here)
        assert seen["rows"][0]["due_on"] == read


async def test_nothing_is_saved_when_something_changed_since(world: World) -> None:
    org = await world.org("Meanwhile")
    here = {"project_id": org.project["id"]}
    raw = sheet(("Title", "Status", "Owner"), ("A", "Second look", org.owner.email))
    path = f"{org.path}/projects/{org.project['id']}"
    r = await org.owner.http.post(
        f"{path}/statuses", json={"name": "Second look", "category": "active"}
    )
    review = r.json()
    seen = await check(org, raw, **here)
    await org.owner.http.put(f"{path}/statuses/{review['id']}", json={"name": "Third look"})
    r = await org.owner.http.get(path)
    assert "Second look" not in {s["name"] for s in r.json()["statuses"]}
    got = await bring_in(org, raw, seen["plan"], status=409, **here)
    assert got["code"] == "changed_since_check"
    assert len(await listed(org)) == 1
    again = await check(org, raw, **here)
    assert again["words"] == [{"word": "Second look", "tasks": 1, "means": None}]


@pytest.mark.parametrize("role", ["", "viewer", "contributor", "manager", "lead"])
async def test_each_role(world: World, role: str) -> None:
    org = await world.org(f"Importing {role}")
    who = await world.join(org, project_role=role)
    here = {"project_id": org.project["id"]}
    raw = sheet(("Title", "Owner", "Labels"), ("A", org.owner.email, "Brand new"))
    if not role:
        await check(org, raw, who, status=404, **here)
        await bring_in(org, raw, "x", who, status=404, **here)
        return
    seen = await check(org, raw, who, **here)
    if role in ("manager", "lead"):
        assert (await bring_in(org, raw, seen["plan"], who, **here))["tasks"] == 1
        return
    assert seen["plan"] is None
    if role == "viewer":
        assert said(seen) == [(None, None)]
        return
    assert said(seen) == [(2, "Owner"), (2, "Labels")]
    raw = sheet(("Title", "Owner"), ("A", who.email), ("B", ""))
    seen = await check(org, raw, who, **here)
    await bring_in(org, raw, seen["plan"], who, **here)
    assert [t["owner_id"] for t in (await listed(org))[1:]] == [str(who.id), None]


async def test_who_may_not_create_projects(world: World) -> None:
    org = await world.org("Only administrators")
    who = await world.join(org, project_role="contributor")
    r = await org.owner.http.get(org.path)
    r = await org.owner.http.patch(
        org.path, json={"members_create_projects": False},
        headers={"If-Match": f'"{r.json()["version"]}"'},
    )  # fmt: skip
    assert r.status_code == 200, r.text
    raw = sheet(("Project", "Title"), ("WEB", "Fine"), ("New", "Not fine"))
    seen = await check(org, raw, who)
    assert said(seen) == [(None, None), (3, "Project")]


async def test_archived_and_someone_elses(world: World) -> None:
    org = await world.org("Closed doors")
    old = await project_of(org, "Old")
    await org.owner.http.post(f"{org.path}/projects/{old['id']}/archive")
    seen = await check(org, sheet(("Title",), ("A",)), project_id=old["id"])
    assert "archived" in seen["troubles"][0]["says"]
    await check(org, sheet(("Title",), ("A",)), project_id=world.b.project["id"], status=404)
    # Two of one name, and only a code tells them apart
    twins = [await project_of(org, "Twin") for _ in range(2)]
    seen = await check(org, sheet(("Project", "Title"), ("twin", "A"), (twins[1]["code"], "B")))
    assert said(seen) == [(2, "Project")]


async def test_files_that_are_not(world: World) -> None:
    org = await world.org("Broken")
    here = {"project_id": org.project["id"]}
    assert (await check(org, "Title", status=422, **here))["code"] == "csv_empty"
    many = "Title\n" + "A\n" * 5001
    assert (await check(org, many, status=422, **here))["code"] == "csv_rows"
    assert (await check(org, "a," * 101 + "a\n1", status=422, **here))["code"] == "csv_columns"
    seen = await check(org, "Foo,Bar\n1,2", **here)
    assert [t["says"] for t in seen["troubles"]] == ["Say which column holds the titles"]
    seen = await check(org, "Title\nA")
    assert [t["says"] for t in seen["troubles"]] == ["Choose the project these tasks go to"]
    # What other programs make of a file: a byte order mark, semicolons, short rows, odd characters
    raw = "\ufeffTitle;Estimate;Notes\r\nOne\0;1,5\r\n\r\nTwo\r\n"
    seen = await check(org, raw, **here)
    assert [(r["row"], r["title"], r["estimate_secs"]) for r in seen["rows"]] == [
        (2, "One", 5400), (4, "Two", None),
    ]  # fmt: skip


async def test_an_export_comes_back(world: World) -> None:
    org = await world.org("There and back")
    pages = await add_field(org, "Pages", "number")
    parent = await new_task(
        org, title="=Parent", label_ids=[org.label["id"]], priority=0, due_on="2026-04-01",
        estimate_secs=5400, custom={pages["id"]: 2.5},
    )  # fmt: skip
    await new_task(org, title="Child", parent_id=parent["id"])
    r = await org.owner.http.post(f"{org.path}/projects/{org.project['id']}/export")
    raw = zipfile.ZipFile(io.BytesIO(r.content)).read("tasks.csv").decode()
    # It names people, and people are matched by email alone
    here = {"project_id": org.project["id"], "leave_people_out": True}
    seen = await check(org, raw, **here)
    assert seen["troubles"] == []
    await bring_in(org, raw, seen["plan"], **here)
    same = ("title", "priority", "label_ids", "due_on", "estimate_secs", "custom", "status_id")
    before = [t for t in await listed(org) if t["number"] <= 3]
    after = [t for t in await listed(org) if t["number"] > 3]
    assert [{f: t[f] for f in same} for t in after] == [{f: t[f] for f in same} for t in before]
    assert after[2]["parent_id"] == after[1]["id"]


async def test_the_same_import_twice_saves_once(world: World) -> None:
    org = await world.org("Import twice")
    raw = sheet(("Project", "Title"), ("Fresh", "A"))
    seen = await check(org, raw)
    key = {"Idempotency-Key": f"import-{uuid7()}"}
    body = {"csv": raw, "plan": seen["plan"]}
    replies = await asyncio.gather(
        *(org.owner.http.post(f"{org.path}/imports", json=body, headers=key) for _ in range(2))
    )
    assert replies[0].json() == replies[1].json()
    r = await org.owner.http.get(f"{org.path}/projects", params={"q": "Fresh"})
    assert len(r.json()["items"]) == 1


async def test_5000_tasks_take_a_moment(world: World) -> None:
    org = await world.org("Thousands")
    rows = [
        (f"Task {i}", org.owner.email, "Doing", "High", "2026-05-01", "2h", f"Label {i % 40}",
         "Some words to say what it is about. " * 4, f"Task {i - 1}" if i % 2 else "")
        for i in range(5000)
    ]  # fmt: skip
    raw = sheet(
        ("Title", "Owner", "Status", "Priority", "Due", "Estimate", "Labels", "Notes", "Parent"),
        *rows,
    )
    here = {"project_id": org.project["id"]}
    start = time.perf_counter()
    seen = await check(org, raw, **here)
    checked = time.perf_counter() - start
    assert (seen["tasks"], seen["trouble_count"]) == (5000, 0)
    start = time.perf_counter()
    assert (await bring_in(org, raw, seen["plan"], **here))["tasks"] == 5000
    saved = time.perf_counter() - start
    print({"check": round(checked, 2), "save": round(saved, 2)})
    assert checked < 3
    assert saved < 15
