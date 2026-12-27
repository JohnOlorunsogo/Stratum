"""VIW-3 and ORG-6: one person's work across projects, and who takes it over when they leave."""

import asyncio
from typing import Any
from uuid import UUID, uuid7

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from core.kit.db import Database, Module
from tests.test_teams import catch_up, team
from tests.test_work import new_task
from tests.world import Org, Person, World, audited


async def mine(org: Org, who: Person, **params: Any) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    cursor: str | None = None
    while True:
        r = await who.http.get(
            f"{org.path}/my-work", params=params | ({"cursor": cursor} if cursor else {})
        )
        assert r.status_code == 200, r.text
        items += r.json()["items"]
        cursor = r.json()["next_cursor"]
        if cursor is None:
            return items


async def titles(org: Org, who: Person, **params: Any) -> list[str]:
    return [t["title"] for t in await mine(org, who, **params)]


async def project(org: Org, name: str, visibility: str = "private") -> dict[str, Any]:
    body = {"name": name, "code": f"P{uuid7().hex[-8:]}".upper(), "visibility": visibility}
    r = await org.owner.http.post(f"{org.path}/projects", json=body)
    assert r.status_code == 201, r.text
    return dict(r.json())


async def put_on(org: Org, on: dict[str, Any], who: UUID | str, role: str, kind: str = "user"):  # type: ignore[no-untyped-def]
    r = await org.owner.http.post(
        f"{org.path}/projects/{on['id']}/members", json={"kind": kind, "id": str(who), "role": role}
    )
    assert r.status_code == 201, r.text


async def task(org: Org, on: dict[str, Any], title: str, **more: Any) -> dict[str, Any]:
    body = {"project_id": on["id"], "title": title} | more
    r = await org.owner.http.post(f"{org.path}/tasks", json=body)
    assert r.status_code == 201, r.text
    return dict(r.json())


async def now(org: Org, given: dict[str, Any]) -> dict[str, Any]:
    r = await org.owner.http.get(f"{org.path}/tasks/{given['id']}")
    assert r.status_code == 200, r.text
    return dict(r.json())


async def test_open_tasks_from_every_project_by_urgency(world: World) -> None:
    org = await world.org("My work")
    pat = await world.join(org, project_role="contributor")
    other = await project(org, "Other")
    await put_on(org, other, pat.id, "contributor")
    me = str(pat.id)
    done = next(s["id"] for s in org.project["statuses"] if s["category"] == "done")
    await new_task(org, title="No date", owner_id=me, priority=0)
    await task(org, other, "Later", owner_id=me, due_on="2031-01-02")
    await new_task(org, title="Helping", contributor_ids=[me], due_on="2030-01-01")
    await task(org, other, "Critical", owner_id=me, due_on="2030-01-01", priority=0)
    await new_task(org, title="Finished", owner_id=me, status_id=done)
    await new_task(org, title="Someone else's")
    expected = ["Critical", "Helping", "Later", "No date"]
    assert await titles(org, pat) == expected
    # Page by page it is the same list
    assert await titles(org, pat, limit=1) == expected
    first = (await mine(org, pat))[0]
    assert (first["project_name"], first["status"]["category"]) == ("Other", "backlog")


async def test_only_from_projects_still_open_to_them(world: World) -> None:
    org = await world.org("Closed off")
    pat = await world.join(org)
    ways = {n: await project(org, n) for n in ("Left", "Archived", "Deleted", "Stays")}
    for name, p in ways.items():
        await put_on(org, p, pat.id, "contributor")
        await task(org, p, name, owner_id=str(pat.id))
    binned = await task(org, ways["Stays"], "Binned", owner_id=str(pat.id))
    assert len(await titles(org, pat)) == 5
    http, base = org.owner.http, f"{org.path}/projects"
    for r in (
        await http.delete(f"{base}/{ways['Left']['id']}/members/{pat.id}"),
        await http.post(f"{base}/{ways['Archived']['id']}/archive"),
        await http.delete(f"{base}/{ways['Deleted']['id']}"),
        await http.delete(f"{org.path}/tasks/{binned['id']}"),
    ):
        assert r.is_success, r.text
    assert await titles(org, pat) == ["Stays"]


async def test_leads_see_what_needs_an_owner(world: World) -> None:
    org = await world.org("Needs owner")
    helper = await world.join(org, project_role="contributor")
    manager = await world.join(org, project_role="manager")
    await new_task(org, title="Nobody's", owner_id=None)
    assert await titles(org, manager, needs_owner=True) == ["Nobody's"]
    assert await titles(org, org.owner, needs_owner=True) == ["Nobody's"]
    assert await titles(org, helper, needs_owner=True) == []
    assert "Nobody's" not in await titles(org, org.owner)


async def leave(org: Org, who: Person, heir: Person | None = None) -> Any:
    return await org.owner.http.delete(
        f"{org.path}/members/{who.id}", params={"hand_over_to": str(heir.id)} if heir else {}
    )


async def test_handing_over_opens_nothing_private(
    world: World, db: Database, relay_engine: AsyncEngine
) -> None:
    org = await world.org("Handover")
    pat, heir, third = [await world.join(org) for _ in range(3)]
    shared, opened, secret = (
        await project(org, "Shared"),
        await project(org, "Opened", "organization"),
        await project(org, "Secret"),
    )
    through_team = await project(org, "Through a team")
    crew = await team(org, "Crew", heir)
    for p in (shared, opened, secret, through_team):
        await put_on(org, p, pat.id, "contributor")
        await put_on(org, p, third.id, "contributor")
    await put_on(org, shared, heir.id, "viewer")
    await put_on(org, through_team, crew["id"], "contributor", "team")
    me = str(pat.id)
    owned = {
        p["name"]: await task(org, p, p["name"], owner_id=me, contributor_ids=[str(third.id)])
        for p in (shared, opened, secret, through_team)
    }
    both = await task(org, shared, "Both", owner_id=me, contributor_ids=[str(heir.id)])
    helped = await task(org, secret, "Helped", contributor_ids=[me, str(third.id)])
    done = next(s["id"] for s in shared["statuses"] if s["category"] == "done")
    finished = await task(org, shared, "Finished", owner_id=me, status_id=done)
    binned = await task(org, shared, "Binned", owner_id=me)
    assert (await org.owner.http.delete(f"{org.path}/tasks/{binned['id']}")).status_code == 204

    r = await org.owner.http.get(f"{org.path}/members/{pat.id}/open-tasks")
    assert r.json() == {"count": 5}
    assert (await leave(org, pat, heir)).status_code == 204
    await catch_up(world, relay_engine, db)

    after = {name: await now(org, t) for name, t in owned.items()}
    assert {n: t["owner_id"] for n, t in after.items()} == {
        "Shared": str(heir.id), "Opened": str(heir.id), "Through a team": str(heir.id),
        "Secret": None,
    }  # fmt: skip
    assert all(t["contributor_ids"] == [str(third.id)] for t in after.values())
    assert (await now(org, both))["contributor_ids"] == []
    assert (await now(org, helped))["contributor_ids"] == [str(third.id)]
    # Finished work keeps saying who did it
    assert (await now(org, finished))["owner_id"] == me
    r = await org.owner.http.post(f"{org.path}/tasks/{binned['id']}/restore")
    assert r.json()["owner_id"] == str(heir.id)

    codes = {
        p["name"]: (await heir.http.get(f"{org.path}/projects/{p['id']}")).status_code
        for p in (shared, opened, secret)
    }
    assert codes == {"Shared": 200, "Opened": 200, "Secret": 404}
    assert "Secret" not in await titles(org, heir)
    assert "Secret" in await titles(org, org.owner, needs_owner=True)
    r = await org.owner.http.get(f"{org.path}/projects/{opened['id']}/members")
    roles = {m["principal_id"]: m["role"] for m in r.json()["members"]}
    assert roles[str(heir.id)] == "contributor"
    r = await org.owner.http.get(f"{org.path}/tasks/{both['id']}/history")
    said = {c["field"]: (c["before"], c["after"]) for c in r.json()["items"]}
    assert said["owner_id"] == (me, str(heir.id))
    assert said["contributor_ids"] == ([str(heir.id)], [])
    detail = [e["data"]["detail"] for a, e in await audited(world, org) if a == "member.removed"]
    assert detail == [{"role": "member", "how": "removed", "handed_to": str(heir.id)}]


async def test_leaving_without_naming_anyone(
    world: World, db: Database, relay_engine: AsyncEngine
) -> None:
    org = await world.org("No heir")
    pat = await world.join(org, project_role="contributor")
    left = await new_task(org, title="Left behind", owner_id=str(pat.id))
    assert (await pat.http.get(f"{org.path}/members/{pat.id}/open-tasks")).json() == {"count": 1}
    assert (await pat.http.delete(f"{org.path}/members/{pat.id}")).status_code == 204
    await catch_up(world, relay_engine, db)
    assert (await now(org, left))["owner_id"] is None


async def test_who_may_hand_over_to_whom(world: World) -> None:
    org = await world.org("Refused")
    pat, guest = await world.join(org), await world.join(org, "guest")
    for heir in (pat, guest, world.b.owner):
        r = await leave(org, pat, heir)
        assert (r.status_code, r.json()["code"]) == (422, "cannot_take_over")
    # Only administrators give work to others
    r = await pat.http.delete(
        f"{org.path}/members/{pat.id}", params={"hand_over_to": str(org.viewer.id)}
    )
    assert r.status_code == 403
    r = await pat.http.get(f"{org.path}/members/{org.viewer.id}/open-tasks")
    assert r.status_code in (403, 404)


async def test_a_late_handover_leaves_new_work_alone(
    world: World, db: Database, relay_engine: AsyncEngine
) -> None:
    """They left, came back and were given a task before Background got round to it."""
    org = await world.org("Late")
    pat = await world.join(org, project_role="contributor")
    old = await new_task(org, title="Old", owner_id=str(pat.id))
    assert (await leave(org, pat)).status_code == 204
    async with world.run.db.transaction(Module.IDENTITY, org_id=org.id, user_id=org.owner.id) as tx:
        await tx.run(
            "UPDATE identity.membership SET ended_at = NULL WHERE org_id = :o AND user_id = :u",
            o=org.id, u=pat.id,
        )  # fmt: skip
    new = await new_task(org, title="New", owner_id=str(pat.id))
    await catch_up(world, relay_engine, db)
    assert (await now(org, old))["owner_id"] is None
    assert (await now(org, new))["owner_id"] == str(pat.id)


async def test_an_heir_who_leaves_next_passes_it_on(
    world: World, db: Database, relay_engine: AsyncEngine
) -> None:
    org = await world.org("Twice")
    pat, heir = await world.join(org), await world.join(org)
    opened = await project(org, "Opened", "organization")
    await put_on(org, opened, pat.id, "contributor")
    given = await task(org, opened, "Given", owner_id=str(pat.id))
    assert (await leave(org, pat, heir)).status_code == 204
    assert (await leave(org, heir, org.member)).status_code == 204
    await catch_up(world, relay_engine, db)
    # The heir was gone before the first handover ran, so nobody has it now
    assert (await now(org, given))["owner_id"] is None
    r = await org.owner.http.get(f"{org.path}/projects/{opened['id']}/members")
    assert {m["principal_id"] for m in r.json()["members"]} == {str(org.owner.id)}


async def test_a_project_without_a_lead_can_be_taken_on(
    world: World, db: Database, relay_engine: AsyncEngine
) -> None:
    org = await world.org("No lead")
    boss = await world.join(org, "administrator")
    names: dict[str, str] = {}
    for visibility in ("private", "organization"):
        r = await org.owner.http.post(
            f"{org.path}/projects",
            json={"name": visibility, "code": visibility[:3].upper(), "visibility": visibility},
        )
        names[visibility] = r.json()["id"]
    listed = (await boss.http.get(f"{org.path}/closed-projects")).json()
    assert "organization" not in {p["name"] for p in listed}
    async with world.run.db.transaction(Module.IDENTITY, org_id=org.id, user_id=boss.id) as tx:
        await tx.run(
            "UPDATE identity.membership SET role = 'owner' WHERE org_id = :o AND user_id = :u",
            o=org.id, u=boss.id,
        )  # fmt: skip
    r = await boss.http.delete(f"{org.path}/members/{org.owner.id}")
    assert r.status_code == 204, r.text
    await catch_up(world, relay_engine, db)
    listed = (await boss.http.get(f"{org.path}/closed-projects")).json()
    assert {p["name"]: p["leads"] for p in listed} == {
        "private": [],
        "organization": [],
        "Website": [],
    }
    r = await boss.http.post(f"{org.path}/projects/{names['organization']}/take-access")
    assert r.status_code == 204, r.text


async def test_events_say_whose_work_changed(world: World, relay_engine: AsyncEngine) -> None:
    org = await world.org("Whose")
    one, two = [await world.join(org, project_role="contributor") for _ in range(2)]
    made = await new_task(org, title="Passed on", owner_id=str(one.id))
    r = await org.owner.http.patch(
        f"{org.path}/tasks/{made['id']}", json={"owner_id": str(two.id)},
        headers={"If-Match": '"1"'},
    )  # fmt: skip
    assert r.status_code == 200
    await audited(world, org)
    async with relay_engine.connect() as conn:
        rows = await conn.execute(
            text(
                "SELECT envelope FROM events.event_log WHERE org_id = :o"
                " AND envelope->>'subject' = :t ORDER BY position"
            ),
            {"o": org.id, "t": made["id"]},
        )
        people = [set(r.envelope["data"]["people"]) for r in rows]
    assert people == [{str(one.id)}, {str(one.id), str(two.id)}]


async def test_what_has_to_wait_says_for_what(world: World, relay_engine: AsyncEngine) -> None:
    org = await world.org("Waiting")
    pat = await world.join(org, project_role="contributor")
    me = str(pat.id)
    first, start, both = [await new_task(org, title=t) for t in ("First", "Start", "Both")]
    end = await new_task(org, title="Only its end", owner_id=me)
    last = await new_task(org, title="Last", owner_id=me)
    for before, after, kind in (
        (first, last, "FS"), (start, last, "SS"), (both, last, "FS"), (first, end, "FF"),
    ):  # fmt: skip
        path = f"{org.path}/tasks/{after['id']}/dependencies/{before['id']}"
        assert (await org.owner.http.put(path, json={"kind": kind})).status_code == 200

    async def waits() -> dict[str, list[str]]:
        return {t["title"]: [w["title"] for w in t["waits_for"]] for t in await mine(org, pat)}

    async def put(what: dict[str, Any], category: str) -> None:
        status = next(s["id"] for s in org.project["statuses"] if s["category"] == category)
        was = await now(org, what)
        r = await org.owner.http.patch(
            f"{org.path}/tasks/{what['id']}", json={"status_id": status},
            headers={"If-Match": f'"{was["version"]}"'},
        )  # fmt: skip
        assert r.status_code == 200, r.text

    assert await waits() == {"Last": ["First", "Start", "Both"], "Only its end": []}
    await put(first, "active")
    await put(start, "active")
    assert (await waits())["Last"] == ["First", "Both"]
    await put(first, "done")
    r = await org.owner.http.delete(f"{org.path}/tasks/{both['id']}")
    assert r.status_code == 204
    assert (await waits())["Last"] == []

    # Whoever waits hears of each step, though the tasks belong to someone else
    await audited(world, org)
    async with relay_engine.connect() as conn:
        rows = await conn.execute(
            text(
                "SELECT envelope->>'type' AS type, envelope->'data'->'people' AS people"
                " FROM events.event_log WHERE org_id = :o AND envelope->>'type' IN"
                " ('work.task.changed', 'work.task.trashed', 'work.plan.changed') ORDER BY position"
            ),
            {"o": org.id},
        )
        told = [(r.type, me in r.people) for r in rows]
    assert len(told) >= 8
    assert all(heard for _, heard in told), told


async def test_two_leave_at_once_with_shared_projects(
    world: World, db: Database, relay_engine: AsyncEngine
) -> None:
    org = await world.org("Both leave")
    a, b = [await world.join(org, project_role="contributor") for _ in range(2)]
    ours = [await new_task(org, title=str(i), owner_id=str(p.id)) for i, p in enumerate((a, b))]
    done = await asyncio.gather(leave(org, a, org.viewer), leave(org, b, org.viewer))
    assert [r.status_code for r in done] == [204, 204]
    await catch_up(world, relay_engine, db)
    assert [(await now(org, t))["owner_id"] for t in ours] == [str(org.viewer.id)] * 2
