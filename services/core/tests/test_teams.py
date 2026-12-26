"""ORG-5 and PRJ-4: teams, who is on a project, and administrators at a private one."""

import asyncio
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from core.identity.teams import TeamGrants
from core.kit.db import Database, Module
from core.kit.events import Reader, Relay
from core.work.grants import ProjectGrants
from core.work.leaving import Leavers
from tests.test_work import new_task
from tests.world import Org, Person, World, audited


async def team(org: Org, name: str, *people: Person, **more: Any) -> dict[str, Any]:
    body = {"name": name, "member_ids": [str(p.id) for p in people]} | more
    r = await org.owner.http.post(f"{org.path}/teams", json=body)
    assert r.status_code == 201, r.text
    return dict(r.json())


async def put(org: Org, by: Person, who: UUID | str, role: str, kind: str = "user") -> Any:
    return await by.http.post(
        f"{org.path}/projects/{org.project['id']}/members",
        json={"kind": kind, "id": str(who), "role": role},
    )


async def on_project(org: Org) -> dict[str, dict[str, Any]]:
    r = await org.owner.http.get(f"{org.path}/projects/{org.project['id']}/members")
    return {m["principal_id"]: m for m in r.json()["members"]}


async def status(org: Org, who: Person) -> int:
    return (await who.http.get(f"{org.path}/projects/{org.project['id']}")).status_code


async def catch_up(world: World, relay_engine: AsyncEngine, db: Database) -> None:
    """What Background does."""
    while await Relay(relay_engine).run_once():
        pass
    teams, projects = TeamGrants(relay_engine, db), ProjectGrants(relay_engine, db)
    teams.authz = projects.authz = world.run.authz
    leavers = Leavers(relay_engine, db)
    leavers.runtime = world.run
    readers: list[Reader] = [leavers, teams, projects]
    for reader in readers:
        while await reader.run_once():
            pass
        while await Relay(relay_engine).run_once():
            pass


async def test_a_team_joins_a_project_as_one(world: World) -> None:
    org = await world.org("Teams")
    ann, bo = await world.join(org), await world.join(org)
    made = await team(org, "Builders", ann, lead_id=str(ann.id))
    assert await status(org, ann) == 404
    r = await put(org, org.owner, made["id"], "contributor", "team")
    assert r.status_code == 201, r.text
    assert {p["user_id"] for p in r.json()["people"]} >= {str(ann.id)}
    assert [await status(org, p) for p in (ann, bo)] == [200, 404]
    listed = (await ann.http.get(f"{org.path}/projects")).json()["items"]
    assert [p["id"] for p in listed] == [org.project["id"]]
    # Someone here only through a team can own a task
    await new_task(org, owner_id=str(ann.id))
    r = await org.owner.http.patch(
        f"{org.path}/teams/{made['id']}",
        json={"member_ids": [str(bo.id)], "lead_id": None}, headers={"If-Match": '"1"'},
    )  # fmt: skip
    assert (r.status_code, r.json()["version"]) == (200, 2)
    assert [await status(org, p) for p in (ann, bo)] == [404, 200]


async def test_a_removed_team_takes_its_access_along(
    world: World, relay_engine: AsyncEngine, db: Database
) -> None:
    org = await world.org("Gone")
    ann = await world.join(org)
    made = await team(org, "Short", ann)
    await put(org, org.owner, made["id"], "manager", "team")
    assert await status(org, ann) == 200
    assert (await org.owner.http.delete(f"{org.path}/teams/{made['id']}")).status_code == 204
    assert await status(org, ann) == 404, "at once, before Background catches up"
    await catch_up(world, relay_engine, db)
    assert made["id"] not in await on_project(org)


async def test_leaving_the_organization_leaves_its_teams(world: World) -> None:
    org = await world.org("Leaves")
    ann = await world.join(org)
    made = await team(org, "Left", ann, lead_id=str(ann.id))
    await put(org, org.owner, made["id"], "manager", "team")
    assert (await ann.http.delete(f"{org.path}/members/{ann.id}")).status_code == 204
    await world.add(org, ann)
    assert await status(org, ann) == 404
    now = (await org.owner.http.get(f"{org.path}/teams")).json()
    left = next(t for t in now if t["id"] == made["id"])
    assert (left["member_ids"], left["lead_id"], left["version"]) == ([], None, 2)


async def test_team_rules(world: World) -> None:
    org = await world.org("Rules")
    ann, guest = await world.join(org), await world.join(org, "guest")
    await team(org, "Named", ann)
    for body, code, answer in (
        ({"name": "NAMED"}, 409, "name_taken"),
        ({"name": "G", "member_ids": [str(guest.id)]}, 422, "not_a_member"),
        ({"name": "O", "member_ids": [str(world.b.owner.id)]}, 422, "not_a_member"),
        ({"name": "L", "lead_id": str(ann.id)}, 422, "lead_not_in_team"),
    ):
        r = await org.owner.http.post(f"{org.path}/teams", json=body)
        assert (r.status_code, r.json()["code"]) == (code, answer)
    assert (await ann.http.post(f"{org.path}/teams", json={"name": "Mine"})).status_code == 403
    assert (await guest.http.get(f"{org.path}/teams")).status_code == 404


async def test_only_leads_decide_who_is_on_a_project(world: World) -> None:
    org = await world.org("Deciding")
    ann = await world.join(org)
    for role, code in (("manager", 403), ("contributor", 403), ("viewer", 403), ("", 404)):
        who = await world.join(org, project_role=role)
        assert (await put(org, who, ann.id, "viewer")).status_code == code
        r = await who.http.delete(
            f"{org.path}/projects/{org.project['id']}/members/{org.viewer.id}"
        )
        assert r.status_code == code
    assert (await put(org, org.owner, ann.id, "viewer")).status_code == 201
    r = await put(org, org.owner, ann.id, "lead")
    assert (r.status_code, r.json()["code"]) == (409, "already_there")
    r = await put(org, org.owner, world.b.owner.id, "viewer")
    assert (r.status_code, r.json()["code"]) == (422, "not_a_member")
    assert (await put(org, org.owner, ann.id, "client")).status_code == 422


async def test_roles_change_with_a_version_and_people_may_leave(world: World) -> None:
    org = await world.org("Changing")
    path = f"{org.path}/projects/{org.project['id']}/members/{org.viewer.id}"

    async def to(role: str, version: int) -> int:
        r = await org.owner.http.patch(
            path, json={"role": role}, headers={"If-Match": f'"{version}"'}
        )
        return r.status_code

    assert [await to("manager", 1), await to("lead", 1), await to("lead", 2)] == [200, 412, 200]
    assert (await org.viewer.http.delete(path)).status_code == 204
    assert await status(org, org.viewer) == 404
    facts = [e["data"]["detail"] for a, e in await audited(world, org)
             if a == "project.members_changed"][-3:]  # fmt: skip
    assert [(f.get("role_before"), f["role"]) for f in facts] == [
        ("viewer", "manager"), ("manager", "lead"), ("lead", "none"),
    ]  # fmt: skip


async def test_the_last_lead_stays(world: World) -> None:
    org = await world.org("Last lead")
    ann = await world.join(org)
    path = f"{org.path}/projects/{org.project['id']}/members"
    made = await team(org, "Leading", ann)
    # A team can be emptied elsewhere, so it does not count
    await put(org, org.owner, made["id"], "lead", "team")
    r = await org.owner.http.delete(f"{path}/{org.owner.id}")
    assert (r.status_code, r.json()["code"]) == (409, "last_lead")
    other = await world.join(org, project_role="lead")
    replies = await asyncio.gather(
        org.owner.http.delete(f"{path}/{org.owner.id}"), other.http.delete(f"{path}/{other.id}")
    )
    assert sorted(r.status_code for r in replies) == [204, 409]


async def test_an_administrator_takes_access_in_the_open(world: World) -> None:
    org = await world.org("Private")
    admin, member = await world.join(org, "administrator"), org.member
    project = org.project["id"]
    assert await status(org, admin) == 404
    assert (await admin.http.get(f"{org.path}/projects")).json()["items"] == []
    closed = (await admin.http.get(f"{org.path}/closed-projects")).json()
    assert closed == [
        {"id": project, "code": "WEB", "name": "Website", "lead_ids": [str(org.owner.id)],
         "leads": ["Private-owner"]}
    ]  # fmt: skip
    for path, method in (("closed-projects", "GET"), (f"projects/{project}/take-access", "POST")):
        r = await member.http.request(method, f"{org.path}/{path}")
        assert r.status_code == 404
    r = await admin.http.post(f"{org.path}/projects/{project}/take-access")
    assert r.status_code == 204, r.text
    assert await status(org, admin) == 200
    seen = await on_project(org)
    assert seen[str(admin.id)]["role"] == "lead"
    assert seen[str(admin.id)]["took_access_at"]
    assert "project.access_taken" in [a for a, _ in await audited(world, org)]
    assert (await admin.http.get(f"{org.path}/closed-projects")).json() == []


async def test_taking_access_needs_a_recent_sign_in(world: World) -> None:
    org = await world.org("Forgotten")
    admin = await world.join(org, "administrator")
    async with world.run.db.transaction(Module.IDENTITY, org_id=None, user_id=admin.id) as tx:
        await tx.conn.execute(
            text("UPDATE identity.session SET confirmed_at = now() - interval '11 minutes'"
                 " WHERE id = :id"),
            {"id": admin.session_id},
        )  # fmt: skip
    r = await admin.http.post(f"{org.path}/projects/{org.project['id']}/take-access")
    assert (r.status_code, r.json()["code"]) == (403, "confirm_sign_in")
