import asyncio
from collections.abc import AsyncIterator
from typing import Any

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine

from core.kit.config import settings
from core.kit.db import Database
from core.kit.events import Relay
from core.work.grants import ProjectGrants
from core.work.leaving import Leavers
from tests.world import Org, Person, World, audited


async def new_task(org: Org, who: Person | None = None, **values: Any) -> dict[str, Any]:
    r = await (who or org.owner).http.post(
        f"{org.path}/tasks", json={"project_id": org.project["id"], "title": "Task"} | values
    )
    assert r.status_code == 201, r.text
    assert r.headers["etag"] == '"1"'
    return dict(r.json())


async def change(org: Org, who: Person, task: dict[str, Any], version: int, **values: Any) -> Any:
    return await who.http.patch(
        f"{org.path}/tasks/{task['id']}", json=values, headers={"If-Match": f'"{version}"'}
    )


async def test_nothing_larger_than_the_limit_is_read(world: World) -> None:
    http, path = world.a.owner.http, f"{world.a.path}/tasks"
    read = 0

    async def endless() -> AsyncIterator[bytes]:
        nonlocal read
        while True:
            read += 1
            yield b"x" * 2**20

    r = await http.post(path, content=b"{}", headers={"content-length": str(10**12)})
    assert (r.status_code, r.json()["code"]) == (413, "too_large")
    # Nor when it does not say how much is coming
    r = await http.post(path, content=endless(), headers={"content-type": "application/json"})
    assert (r.status_code, r.json()["code"]) == (413, "too_large")
    assert read < 30


async def test_two_editors_get_a_clear_conflict(world: World) -> None:
    org = world.a
    task = await new_task(org)
    replies = await asyncio.gather(
        change(org, org.owner, task, 1, title="One"), change(org, org.owner, task, 1, title="Two")
    )
    assert sorted(r.status_code for r in replies) == [200, 412]
    won = next(r for r in replies if r.status_code == 200).json()
    lost = next(r for r in replies if r.status_code == 412)
    assert lost.headers["content-type"] == "application/problem+json"
    assert lost.json()["code"] == "version_conflict"
    assert lost.json()["current"]["title"] == won["title"]
    assert lost.headers["etag"] == '"2"'


async def test_a_change_needs_a_version(world: World) -> None:
    r = await world.a.owner.http.patch(
        f"{world.a.path}/tasks/{world.a.task['id']}", json={"title": "x"}
    )
    assert (r.status_code, r.json()["code"]) == (428, "version_required")


async def test_null_clears_and_absent_leaves_alone(world: World) -> None:
    org = world.a
    task = await new_task(org, due_on="2027-02-01", estimate_secs=3600)
    r = await change(org, org.owner, task, 1, due_on=None)
    assert (r.json()["due_on"], r.json()["estimate_secs"], r.json()["version"]) == (None, 3600, 2)
    r = await change(org, org.owner, task, 2, due_on=None)
    assert r.json()["version"] == 2, "no real change, so no new version"
    r = await change(org, org.owner, task, 2, title=None)
    assert r.status_code == 422


async def test_bad_values_are_refused(world: World) -> None:
    org = world.a
    outsider = await world.join(org)
    for values, code in (
        ({"start_on": "2027-02-02", "due_on": "2027-02-01"}, "dates_out_of_order"),
        ({"owner_id": str(outsider.id)}, "owner_not_on_project"),
        ({"status_id": world.b.project["statuses"][0]["id"]}, "unknown_status"),
        ({"colour": "red"}, "invalid_request"),
    ):
        r = await org.owner.http.post(
            f"{org.path}/tasks", json={"project_id": org.project["id"], "title": "T"} | values
        )
        assert (r.status_code, r.json()["code"]) == (422, code)


async def test_done_sets_and_clears_the_completion_time(world: World) -> None:
    org = world.a
    by_category = {s["category"]: s["id"] for s in org.project["statuses"]}
    task = await new_task(org)
    r = await change(org, org.owner, task, 1, status_id=by_category["done"])
    assert r.json()["completed_at"]
    r = await change(org, org.owner, task, 2, status_id=by_category["active"])
    assert r.json()["completed_at"] is None


async def test_numbers_stay_unique_when_many_create_at_once(world: World) -> None:
    org = await world.org("Busy")
    made = await asyncio.gather(*(new_task(org) for _ in range(15)))
    assert sorted(t["number"] for t in made) == list(range(2, 17))
    assert len({t["rank"] for t in made}) == 15


async def test_paging_returns_everything_once_in_order(world: World) -> None:
    org = await world.org("Pages")
    for _ in range(6):
        await new_task(org)
    seen: list[int] = []
    cursor = None
    while True:
        params = {"project_id": org.project["id"], "limit": 3} | (
            {"cursor": cursor} if cursor else {}
        )
        page = (await org.owner.http.get(f"{org.path}/tasks", params=params)).json()
        seen += [t["number"] for t in page["items"]]
        cursor = page["next_cursor"]
        if cursor is None:
            break
    assert seen == list(range(1, 8))
    r = await org.owner.http.get(
        f"{org.path}/tasks", params={"project_id": org.project["id"], "cursor": "nonsense"}
    )
    assert (r.status_code, r.json()["code"]) == (400, "invalid_cursor")


async def test_a_repeated_create_makes_one_task(world: World) -> None:
    org = await world.org("Repeat")
    body = {"project_id": org.project["id"], "title": "Once"}
    headers = {"Idempotency-Key": "key-12345678"}
    replies = await asyncio.gather(
        *(org.owner.http.post(f"{org.path}/tasks", json=body, headers=headers) for _ in range(4))
    )
    assert {r.status_code for r in replies} == {201}
    assert len({r.json()["id"] for r in replies}) == 1
    r = await org.owner.http.post(
        f"{org.path}/tasks", json=body | {"title": "Other"}, headers=headers
    )
    assert (r.status_code, r.json()["code"]) == (422, "idempotency_key_reused")


@pytest.mark.parametrize(
    ("role", "create", "edit_other", "edit_own", "assign_own"),
    [
        ("manager", 201, 200, 200, 200),
        ("contributor", 201, 403, 200, 403),
        ("viewer", 403, 403, None, None),
        ("client", 404, 404, None, None),
        ("", 404, 404, None, None),
    ],
)
async def test_roles(
    world: World, role: str, create: int, edit_other: int, edit_own: int | None, assign_own: Any
) -> None:
    org = world.a
    who = await world.join(org, "guest" if role == "client" else "member", role)
    r = await who.http.post(
        f"{org.path}/tasks", json={"project_id": org.project["id"], "title": "Mine"}
    )
    assert r.status_code == create
    other = await new_task(org)
    assert (await change(org, who, other, 1, title="Edited")).status_code == edit_other
    if edit_own:
        mine = r.json()
        assert mine["owner_id"] == str(who.id)
        assert (await change(org, who, mine, 1, title="Edited")).status_code == edit_own
        r = await change(org, who, mine, 2, owner_id=str(org.owner.id))
        assert r.status_code == assign_own


@pytest.mark.parametrize(
    ("role", "sees"),
    [("manager", True), ("contributor", True), ("viewer", True), ("client", False), ("", False)],
)
async def test_who_may_read_inside_the_organization(world: World, role: str, sees: bool) -> None:
    """Row security only separates organizations, so these checks are the only barrier here."""
    org = world.a
    who = await world.join(org, "guest" if role == "client" else "member", role)
    project = org.project["id"]
    wanted = 200 if sees else 404
    for path in (f"projects/{project}", f"tasks/{org.task['id']}", f"tasks?project_id={project}"):
        assert (await who.http.get(f"{org.path}/{path}")).status_code == wanted, path
    r = await who.http.get(f"{org.path}/projects")
    if role == "client":
        assert r.status_code == 404
    else:
        assert [p["id"] for p in r.json()["items"]] == ([project] if sees else [])
    r = await who.http.post(
        "/internal/realtime/authorize",
        json={"access": who.http.cookies["access"], "org_id": str(org.id), "project_id": project},
        headers={"X-Realtime-Secret": settings().realtime_secret},
    )
    assert r.status_code == wanted


async def test_removing_a_person_works_at_once(world: World) -> None:
    org = world.a
    who = await world.join(org, "member", "manager")
    path = f"{org.path}/tasks/{org.task['id']}"
    assert (await who.http.get(path)).status_code == 200
    r = await org.owner.http.delete(f"{org.path}/members/{who.id}")
    assert r.status_code == 204, r.text
    assert (await who.http.get(path)).status_code == 404


async def test_sign_out_and_foreign_origins(world: World) -> None:
    who = await world.join(world.a)
    r = await who.http.post("/v1/auth/sign-out", headers={"Origin": "https://evil.example"})
    assert (r.status_code, r.json()["code"]) == (403, "wrong_origin")
    token = who.http.cookies["access"]
    assert (await who.http.post("/v1/auth/sign-out")).status_code == 204
    who.http.cookies.set("access", token, domain="core.test")
    assert (await who.http.get("/v1/me")).status_code == 401


async def test_project_roles_end_with_the_membership(
    world: World, db: Database, relay_engine: AsyncEngine
) -> None:
    """Someone invited back later must not find their old roles waiting."""
    org = await world.org("Came back")
    lead = await world.join(org, project_role="lead")
    path = f"{org.path}/projects/{org.project['id']}"
    assert (await lead.http.get(path)).status_code == 200
    assert (await org.owner.http.delete(f"{org.path}/members/{lead.id}")).status_code == 204
    while await Relay(relay_engine).run_once():
        pass
    leavers, grants = Leavers(relay_engine, db), ProjectGrants(relay_engine, db)
    grants.authz, leavers.runtime = world.run.authz, world.run
    while await leavers.run_once():
        pass
    detail = [e["data"]["detail"] for a, e in await audited(world, org)
              if a == "project.members_changed"][-1]  # fmt: skip
    assert detail == {"person": str(lead.id), "role_before": "lead", "role": "none"}
    while await grants.run_once():
        pass
    await world.add(org, lead)
    assert (await lead.http.get(path)).status_code == 404
