import asyncio
import csv
import io
from uuid import uuid7

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine

from core.kit.config import settings
from core.kit.db import Module
from core.kit.events import Relay
from core.kit.sheets import safe
from core.platform import audit_log
from core.platform.audit_log import AuditWriter
from tests.world import Org, World


async def catch_up(world: World, relay_engine: AsyncEngine) -> None:
    while await Relay(relay_engine).run_once():
        pass
    while await AuditWriter(relay_engine, world.run.db).run_once():
        pass


async def test_changes_reach_the_log_and_can_be_searched(
    world: World, relay_engine: AsyncEngine
) -> None:
    org = await world.org("Audited")
    r = await org.owner.http.patch(
        f"{org.path}/members/{org.member.id}",
        json={"role": "administrator"},
        headers={"If-Match": '"1"'},
    )
    assert r.status_code == 200, r.text
    await catch_up(world, relay_engine)
    path = f"{org.path}/audit-events"
    everything = (await org.owner.http.get(path, params={"limit": 200})).json()["items"]
    assert [e["seq"] for e in everything] == list(range(len(everything), 0, -1))
    newest = everything[0]
    assert (newest["action"], newest["actor_name"], newest["target_name"]) == (
        "member.changed",
        "Audited-owner",
        "member",
    )
    assert newest["detail"] == {
        "role_before": "member",
        "role": "administrator",
        "extras_before": "",
        "extras": "",
    }
    assert newest["ip"].startswith("10.")

    async def count(**params: str) -> int:
        return len((await org.owner.http.get(path, params=params)).json()["items"])

    assert await count(action="member.changed") == 1
    assert await count(action="member") == 4, "three people added, one changed"
    assert await count(actor=str(org.member.id)) == 0
    assert await count(since="2100-01-01T00:00:00Z") == 0
    assert await count(until="2100-01-01T00:00:00Z") == len(everything)

    seen, cursor = [], None
    while True:
        params = {"limit": "2"} | ({"cursor": cursor} if cursor else {})
        page = (await org.owner.http.get(path, params=params)).json()
        seen += [e["seq"] for e in page["items"]]
        cursor = page["next_cursor"]
        if not cursor:
            break
    assert seen == [e["seq"] for e in everything]


async def test_only_auditors_read_it(world: World, relay_engine: AsyncEngine) -> None:
    org = await world.org("Readers")
    admin = await world.join(org, "administrator")
    for who in (admin, org.member):
        for method, path in (("GET", "audit-events"), ("POST", "audit-events/export")):
            r = await who.http.request(
                method, f"{org.path}/{path}", json={} if method == "POST" else None
            )
            assert r.status_code == 404
    r = await org.owner.http.patch(
        f"{org.path}/members/{admin.id}", json={"extras": ["auditor"]}, headers={"If-Match": '"1"'}
    )
    assert r.status_code == 200, r.text
    assert (await admin.http.get(f"{org.path}/audit-events")).status_code == 200


async def test_an_export_is_safe_to_open_and_is_logged(
    world: World, relay_engine: AsyncEngine
) -> None:
    org = await world.org("Exported")
    bad = await world.person("=cmd|calc")
    await world.add(org, bad)
    await catch_up(world, relay_engine)
    r = await org.owner.http.post(f"{org.path}/audit-events/export", json={"action": "member"})
    assert r.headers["content-type"].startswith("text/csv")
    rows = list(csv.DictReader(io.StringIO(r.text)))
    assert {row["action"] for row in rows} == {"member.added"}
    assert rows[0]["target"] == "'=cmd|calc"
    # Some spreadsheets split cells at a semicolon instead
    assert safe("Ann;=cmd|'/C calc'!A0; +1") == "Ann;'=cmd|'/C calc'!A0; '+1"
    assert all(line.startswith('"') for line in r.text.splitlines())
    await catch_up(world, relay_engine)
    items = (await org.owner.http.get(f"{org.path}/audit-events")).json()["items"]
    assert (items[0]["action"], items[0]["detail"]) == (
        "audit.exported",
        {"records": str(len(rows))},
    )


async def test_two_writers_make_one_chain(world: World, relay_engine: AsyncEngine) -> None:
    org = await world.org("Rivals")
    await asyncio.gather(*(catch_up(world, relay_engine) for _ in range(3)))
    items = (await org.owner.http.get(f"{org.path}/audit-events")).json()["items"]
    assert [e["seq"] for e in items] == list(range(len(items), 0, -1))


async def broken_after(relay_engine: AsyncEngine, org: Org, *statements: str) -> int | None:
    """Change the table as only its owner could, with the protection taken off, check, undo."""
    owner = create_engine(settings().owner_database_url)
    everything = "ALTER TABLE platform.audit_event {} TRIGGER no_change"
    force = "ALTER TABLE platform.audit_{} {} ROW LEVEL SECURITY"
    with owner.begin() as conn:
        conn.execute(
            text("CREATE TABLE platform.kept AS SELECT * FROM platform.audit_event WHERE false")
        )
        for t in ("event", "head"):
            conn.execute(text(force.format(t, "DISABLE")))
        conn.execute(text(everything.format("DISABLE")))
        conn.execute(
            text("INSERT INTO platform.kept SELECT * FROM platform.audit_event WHERE org_id = :o"),
            {"o": org.id},
        )
        for s in statements:
            assert conn.execute(text(s), {"o": org.id}).rowcount > 0
    try:
        return (await audit_log.check(relay_engine)).get(str(org.id))
    finally:
        with owner.begin() as conn:
            conn.execute(text("DELETE FROM platform.audit_event WHERE org_id = :o"), {"o": org.id})
            conn.execute(text("INSERT INTO platform.audit_event SELECT * FROM platform.kept"))
            conn.execute(text("DROP TABLE platform.kept"))
            conn.execute(text(everything.format("ENABLE")))
            for t in ("event", "head"):
                conn.execute(text(force.format(t, "ENABLE")))
        owner.dispose()


async def test_any_alteration_is_found(world: World, relay_engine: AsyncEngine) -> None:
    org = await world.org("Altered")
    await catch_up(world, relay_engine)
    assert str(org.id) not in await audit_log.check(relay_engine)
    mine = "WHERE org_id = :o"
    last = f"(SELECT max(seq) FROM platform.audit_event {mine})"
    changed = f"UPDATE platform.audit_event SET detail = '{{}}' {mine} AND seq = 2"
    removed = f"DELETE FROM platform.audit_event {mine} AND seq = 2"
    # In two steps, because one would meet a number that is still taken, depending on row order
    renumbered = (
        f"UPDATE platform.audit_event SET seq = seq + 1000 {mine} AND seq > 2",
        f"UPDATE platform.audit_event SET seq = seq - 1001 {mine} AND seq > 1000",
    )
    cut = f"DELETE FROM platform.audit_event {mine} AND seq = {last}"
    assert await broken_after(relay_engine, org, changed) == 2
    assert await broken_after(relay_engine, org, removed) == 2
    assert await broken_after(relay_engine, org, removed, *renumbered) == 2
    assert await broken_after(relay_engine, org, cut) is not None
    assert str(org.id) not in await audit_log.check(relay_engine)


@pytest.mark.parametrize("statement", ["UPDATE platform.audit_event SET action = 'x'",
                                       "DELETE FROM platform.audit_event"])  # fmt: skip
async def test_the_application_cannot_change_a_record(world: World, statement: str) -> None:
    for module in (Module.PLATFORM, Module.IDENTITY):
        with pytest.raises(DBAPIError, match="permission denied"):
            async with world.run.db.transaction(module, org_id=world.a.id) as tx:
                await tx.run(statement)


async def test_even_the_owner_is_stopped(world: World) -> None:
    with (
        pytest.raises(DBAPIError, match="cannot be changed"),
        create_engine(settings().owner_database_url).begin() as conn,
    ):
        conn.execute(text("TRUNCATE platform.audit_event"))


async def test_it_holds_ids_and_no_names(world: World, relay_engine: AsyncEngine) -> None:
    org = await world.org("Nameless")
    email = f"{uuid7()}@secret.test"
    r = await org.owner.http.post(f"{org.path}/invitations", json={"email": email})
    assert r.status_code == 201
    await catch_up(world, relay_engine)
    async with world.run.db.transaction(Module.PLATFORM, org_id=org.id) as tx:
        rows = await tx.all("SELECT to_jsonb(e)::text AS all FROM platform.audit_event e")
    everything = " ".join(r.all for r in rows)
    assert "invitation.sent" in everything
    for private in (email, "Nameless", org.owner.email, org.member.email):
        assert private not in everything
