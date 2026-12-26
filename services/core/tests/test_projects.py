from typing import Any
from uuid import UUID, uuid7

from sqlalchemy import text

from core.kit.authz import Grant
from core.kit.db import Module
from tests.world import Org, Person, World


async def every_project(who: Person, org: Org, limit: int = 200) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    cursor = None
    while True:
        params = {"limit": limit} | ({"cursor": cursor} if cursor else {})
        r = await who.http.get(f"{org.path}/projects", params=params)
        assert r.status_code == 200, r.text
        found += r.json()["items"]
        cursor = r.json()["next_cursor"]
        if cursor is None:
            return found


async def test_someone_with_many_projects_sees_them_all(world: World) -> None:
    """The permission engine lists at most 1,000, so the database finds and the engine confirms."""
    org = await world.org("Large")
    who = await world.join(org)
    ids = [uuid7() for _ in range(1_200)]
    async with world.run.db.transaction(Module.WORK, org_id=org.id, user_id=org.owner.id) as tx:
        await tx.conn.execute(
            text(
                "INSERT INTO work.project (org_id, id, code, name, created_by)"
                " VALUES (:org, :id, :code, :name, :by)"
            ),
            [
                {"org": org.id, "id": p, "code": f"P{n}", "name": f"Project {n}", "by": who.id}
                for n, p in enumerate(ids)
            ],
        )
        await tx.conn.execute(
            text(
                "INSERT INTO work.project_member"
                " (org_id, project_id, principal_kind, principal_id, role)"
                " VALUES (:org, :id, 'user', :who, 'viewer')"
            ),
            [{"org": org.id, "id": p, "who": who.id} for p in ids],
        )
    for i in range(0, len(ids), 100):
        await world.run.authz.set_grants(
            add=[Grant(f"user:{who.id}", "viewer", f"project:{p}") for p in ids[i : i + 100]],
            remove=[],
        )
    seen = [UUID(p["id"]) for p in await every_project(who, org)]
    assert len(seen) == 1_200
    assert set(seen) == set(ids)


async def test_the_engine_has_the_last_word(world: World) -> None:
    """The database still names them a member, but their grant is gone."""
    org = await world.org("Last word")
    who = await world.join(org, project_role="viewer")
    assert len(await every_project(who, org)) == 1
    await world.run.authz.set_grants(
        add=[], remove=[Grant(f"user:{who.id}", "viewer", f"project:{org.project['id']}")]
    )
    assert await every_project(who, org) == []


async def test_administrators_may_keep_projects_to_themselves(world: World) -> None:
    org = await world.org("Careful")
    member = await world.join(org)
    admin = await world.join(org, "administrator")

    async def make(who: Person, code: str) -> tuple[int, str | None]:
        r = await who.http.post(f"{org.path}/projects", json={"name": "New", "code": code})
        return r.status_code, r.json().get("code") if r.status_code != 201 else None

    assert await make(member, "ONE") == (201, None)
    r = await org.owner.http.patch(
        org.path, json={"members_create_projects": False}, headers={"If-Match": '"1"'}
    )
    assert r.json()["members_create_projects"] is False
    assert await make(member, "TWO") == (403, "administrators_only")
    assert await make(admin, "TWO") == (201, None)
    me = (await member.http.get("/v1/me")).json()["organizations"]
    assert [o["members_create_projects"] for o in me] == [False]
