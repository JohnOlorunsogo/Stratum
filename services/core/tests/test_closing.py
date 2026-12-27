"""Closing an organization, and what is left of it 30 days later (CMP-3)."""

import json
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid7

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from core.identity import closing as identity_closing
from core.kit import erasing
from core.kit.config import settings
from core.kit.db import Database, Module
from core.kit.erasing import AUDIT, erase_audit, erase_rows
from core.kit.storage import Storage, StorageError
from core.platform import audit_log, closing
from tests.test_audit import catch_up
from tests.world import Org, World, audited, letters


async def close(org: Org, name: str | None = None) -> Any:
    known = (await org.owner.http.get("/v1/me")).json()["organizations"]
    name = name or next(o["name"] for o in known if o["id"] == str(org.id))
    return await org.owner.http.post(f"{org.path}/closing", json={"name": name})


async def pass_time(world: World, org: Org, days: int) -> None:
    async with world.run.db.transaction(Module.IDENTITY, org_id=org.id) as tx:
        await tx.run(
            "UPDATE identity.organization SET closes_at = closes_at - CAST(:d AS interval)"
            " WHERE id = :org",
            d=timedelta(days=days), org=org.id,
        )  # fmt: skip


async def tables(engine: AsyncEngine) -> dict[tuple[str, str], bool]:
    """And whether the eraser may delete from it."""
    async with engine.connect() as conn:
        rows = await conn.execute(
            text(
                "SELECT n.nspname AS schema, c.relname AS name,"
                " has_table_privilege('core_eraser', c.oid, 'DELETE') AS may FROM pg_class c"
                " JOIN pg_namespace n ON n.oid = c.relnamespace"
                " JOIN pg_attribute a ON a.attrelid = c.oid AND a.attname = 'org_id'"
                " WHERE c.relkind IN ('r', 'p') AND NOT c.relispartition AND NOT a.attisdropped"
            )
        )
        return {(r.schema, r.name): r.may for r in rows}


async def counted(world: World, engine: AsyncEngine, org: Org) -> dict[str, int]:
    found = {}
    for schema, name in await tables(engine):
        if schema in set(Module):
            async with world.run.db.transaction(Module(schema), org_id=org.id) as tx:
                n = await tx.value(
                    f"SELECT count(*) FROM {schema}.{name} WHERE org_id = :o", o=org.id
                )
            if n:
                found[f"{schema}.{name}"] = n
    return found


async def test_an_owner_closes_it_and_takes_it_back(world: World) -> None:
    org = await world.org("Hasty")
    member, admin = await world.join(org), await world.join(org, "administrator")
    r = await close(org, "Another one")
    assert (r.status_code, r.json()["code"]) == (422, "wrong_name")
    for who in (member, admin):
        r = await who.http.post(f"{org.path}/closing", json={"name": "x"})
        assert r.status_code == 403
    r = await close(org)
    assert r.status_code == 200, r.text
    left = datetime.fromisoformat(r.json()["closes_at"]) - datetime.now(UTC)
    assert timedelta(days=29, hours=23) < left <= timedelta(days=30)
    assert (await letters(world, org.owner.email))[-1].kind == "organization_closing"

    for who in (org.owner, member, admin):
        r = await who.http.get(f"{org.path}/projects")
        assert (r.status_code, r.json()["code"]) == (403, "closing")
        mine = (await who.http.get("/v1/me")).json()["organizations"][0]
        assert (mine["need"], bool(mine["closes_at"])) == ("closing", True)
    # An owner can still take everything along. Nobody else
    assert (await org.owner.http.post(f"{org.path}/exports")).status_code == 201
    assert (await admin.http.post(f"{org.path}/exports")).status_code == 403
    assert (await admin.http.delete(f"{org.path}/closing")).status_code == 403

    r = await close(org)
    assert (r.status_code, r.json()["code"]) == (403, "closing")
    assert (await org.owner.http.delete(f"{org.path}/closing")).status_code == 204
    assert (await member.http.get(f"{org.path}/projects")).status_code == 200
    r = await org.owner.http.delete(f"{org.path}/closing")
    assert (r.status_code, r.json()["code"]) == (409, "not_closing")
    acts = [a for a, _ in await audited(world, org)]
    assert acts[-2:] == ["organization.closing", "organization.kept"] or {
        "organization.closing", "organization.kept"
    } <= set(acts)  # fmt: skip


async def test_owners_are_reminded_once(world: World, relay_engine: AsyncEngine) -> None:
    org = await world.org("Forgotten")
    await close(org)

    async def reminded() -> int:
        await identity_closing.remind(relay_engine, world.run.db)
        found = await letters(world, org.owner.email)
        return sum(x.kind == "organization_closing_soon" for x in found)

    assert await reminded() == 0
    await pass_time(world, org, 24)
    assert [await reminded(), await reminded()] == [1, 1]


async def test_everything_goes_and_nothing_of_others(
    world: World, relay_engine: AsyncEngine
) -> None:
    org, other = await world.org("Finished"), await world.org("Neighbor")
    for o in (org, other):
        await world.throw_away(o)
        await world.file(o, o.owner, "plan.txt", b"plan " * 100, project_id=o.project["id"])
    await world.scanned()
    before = await counted(world, relay_engine, org)
    assert len(before) > 40
    neighbor = await counted(world, relay_engine, other)
    storage: Storage = world.run.storage
    version = await _a_file(world, org)
    assert await storage.size(version) == 500

    await close(org)
    await closing.erase_closed(relay_engine, world.run)
    assert await counted(world, relay_engine, org) != {}
    assert await storage.size(version) == 500

    await pass_time(world, org, 30)
    r = await org.owner.http.delete(f"{org.path}/closing")
    assert r.status_code in (404, 409)  # Too late
    await closing.erase_closed(relay_engine, world.run)

    left = await counted(world, relay_engine, org)
    assert set(left) <= AUDIT
    assert await storage.size(version) is None
    assert (await org.owner.http.get("/v1/me")).json()["organizations"] == []
    assert (await org.owner.http.get(f"{org.path}/projects")).status_code == 404
    for kind, i in (("organization", org.id), ("project", UUID(org.project["id"]))):
        page = await world.run.authz._call(
            "POST", f"{world.run.authz._path}/read", json={"tuple_key": {"object": f"{kind}:{i}"}}
        )
        assert page["tuples"] == []
    async with world.run.db.transaction(Module.PLATFORM, org_id=org.id) as tx:
        report = await tx.one("SELECT * FROM platform.closure WHERE organization = :o", o=org.id)
    assert report is not None
    assert report.files >= 1
    assert report.rows["work.task"] == before["work.task"]
    said = (await letters(world, org.owner.email))[-1]
    assert said.kind == "organization_deleted"
    assert "Finished" in said.text

    # The neighbor did not notice
    assert await counted(world, relay_engine, other) == neighbor
    assert await storage.size(await _a_file(world, other)) == 500
    assert (await other.owner.http.get(f"{other.path}/projects")).status_code == 200


async def _a_file(world: World, org: Org) -> str:
    async with world.run.db.transaction(Module.FILE, org_id=org.id) as tx:
        found = await tx.value(
            "SELECT id FROM file.version WHERE org_id = :o AND size = 500 LIMIT 1", o=org.id
        )
    return f"{org.id}/{found}"


async def test_uploads_under_way_go_with_the_files(world: World) -> None:
    storage, start = world.run.storage, f"{uuid7()}/"
    for i in range(12):
        await storage.put(f"{start}{i} of 12/ü&.txt", b"x", "text/plain")
    key = f"{start}half"
    handle = await storage.begin(key)
    await storage.send_part(key, handle, 1, b"y" * 100)
    beside = f"{uuid7()}/kept"
    await storage.put(beside, b"x", "text/plain")
    assert await storage.erase_below(start) == 12
    assert await storage.erase_below(start) == 0
    with pytest.raises(StorageError):
        await storage.send_part(key, handle, 2, b"y")
    assert await storage.size(beside) == 1


async def test_the_log_of_who_did_what_goes_later(world: World, relay_engine: AsyncEngine) -> None:
    org = await world.org("On record")
    await close(org)
    await catch_up(world, relay_engine)
    await pass_time(world, org, 30)
    await closing.erase_closed(relay_engine, world.run)
    # A year for everyone
    assert set(await counted(world, relay_engine, org)) == AUDIT
    await closing.erase_closed(relay_engine, world.run)
    assert set(await counted(world, relay_engine, org)) == AUDIT
    async with relay_engine.connect() as conn:
        until = await conn.scalar(
            text("SELECT audit_until - now() FROM platform.closure WHERE organization = :o"),
            {"o": org.id},
        )
    assert timedelta(days=364) < until <= timedelta(days=365)
    # Not even the program that may delete gets at it before its time
    await erase_audit(relay_engine, org.id)
    assert set(await counted(world, relay_engine, org)) == AUDIT

    owner = create_async_engine(settings().owner_database_url)
    async with owner.begin() as conn:
        await conn.execute(
            text("UPDATE platform.closure SET audit_until = now() WHERE organization = :o"),
            {"o": org.id},
        )
    await owner.dispose()
    await closing.erase_closed(relay_engine, world.run)
    assert await counted(world, relay_engine, org) == {}
    assert str(org.id) not in await audit_log.check(relay_engine)


async def test_the_database_guards_what_is_in_use(world: World, relay_engine: AsyncEngine) -> None:
    """Even when a program asks for the wrong one."""
    org = await world.org("In use")
    await world.throw_away(org)
    before = await counted(world, relay_engine, org)
    assert await erase_rows(relay_engine, org.id) == {}
    await close(org)
    assert await erase_rows(relay_engine, org.id) == {}
    after = await counted(world, relay_engine, org)
    assert {k: after.get(k) for k in before if k not in AUDIT} == {
        k: v for k, v in before.items() if k not in AUDIT
    }


async def test_a_failure_is_tried_again_and_keeps_nobody_waiting(
    world: World, relay_engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    stuck, fine = await world.org("Stuck"), await world.org("Fine")
    for org, days in ((stuck, 31), (fine, 30)):
        await close(org)
        await pass_time(world, org, days)
    real = Storage.erase_below

    async def fails(self: Storage, start: str) -> int:
        if start.startswith(str(stuck.id)):
            raise RuntimeError("the storage is away")
        return await real(self, start)

    monkeypatch.setattr(Storage, "erase_below", fails)
    with pytest.raises(RuntimeError, match="away"):
        await closing.erase_closed(relay_engine, world.run)
    assert set(await counted(world, relay_engine, fine)) <= AUDIT
    assert "work.project" in await counted(world, relay_engine, stuck)
    monkeypatch.undo()
    await closing.erase_closed(relay_engine, world.run)
    assert set(await counted(world, relay_engine, stuck)) <= AUDIT


async def test_a_failure_at_the_very_end(
    world: World, relay_engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The last step takes the organization itself. What only that leads to must be safe before."""
    org = await world.org("Nearly gone")
    async with relay_engine.begin() as conn:
        await conn.execute(
            text(
                "INSERT INTO events.held (reader, event_id, envelope, error) VALUES"
                " ('a reader', :id, CAST(:envelope AS jsonb), 'x')"
            ),
            {"id": uuid7(), "envelope": json.dumps({"orgid": str(org.id)})},
        )
    await close(org)
    await catch_up(world, relay_engine)
    await pass_time(world, org, 30)
    real = erasing._delete

    async def fails(engine: AsyncEngine, org_id: UUID, tables: dict[str, str]) -> dict[str, int]:
        if "identity.organization" in tables:
            raise RuntimeError("the connection broke")
        return await real(engine, org_id, tables)

    monkeypatch.setattr(erasing, "_delete", fails)
    for _ in range(3):
        with pytest.raises(RuntimeError, match="broke"):
            await closing.erase_closed(relay_engine, world.run)
    monkeypatch.undo()
    await closing.erase_closed(relay_engine, world.run)
    assert set(await counted(world, relay_engine, org)) <= AUDIT
    async with relay_engine.connect() as conn:
        assert await conn.scalar(
            text("SELECT count(*) FROM platform.closure WHERE organization = :o"), {"o": org.id}
        )
        assert not await conn.scalar(
            text("SELECT count(*) FROM events.held WHERE envelope->>'orgid' = :o"),
            {"o": str(org.id)},
        )
    # Its owner hears of it once, although all other events of it are gone
    async with world.run.db.transaction(Module.IDENTITY, org_id=None) as tx:
        mails = await tx.all(
            "SELECT id FROM identity.mail WHERE recipient = :to AND kind = 'organization_deleted'",
            to=org.owner.email,
        )
    assert len(mails) == 1
    async with relay_engine.connect() as conn:
        assert await conn.scalar(
            text("SELECT count(*) FROM events.outbox WHERE payload->>'subject' = :id"),
            {"id": str(mails[0].id)},
        )


async def test_every_table_can_be_erased(relay_engine: AsyncEngine) -> None:
    """A new table with an `org_id` calls `kit.erasable` in its migration."""
    async with relay_engine.connect() as conn:
        rows = await conn.execute(
            text(
                "SELECT schemaname || '.' || tablename AS name FROM pg_policies"
                " WHERE policyname = 'only_closed' AND permissive = 'RESTRICTIVE'"
                "  AND roles = '{core_eraser}'"
            )
        )
        guarded = {r.name for r in rows}
    for (schema, name), may in (await tables(relay_engine)).items():
        assert may, name
        assert f"{schema}.{name}" in guarded


async def test_one_we_refused_goes_too(
    world: World, db: Database, relay_engine: AsyncEngine
) -> None:
    from core.identity import operator_view

    who = await world.person(domain="mailinator.com")
    r = await who.http.post("/v1/orgs", json={"name": f"Refused {uuid7()}"})
    org_id = UUID(r.json()["id"])
    await operator_view.decide(db, org_id, approve=False)
    assert org_id not in await identity_closing.due(relay_engine)
    async with db.transaction(Module.IDENTITY, org_id=org_id) as tx:
        await tx.run("UPDATE identity.organization SET closes_at = now() WHERE id = :o", o=org_id)
    await closing.erase_closed(relay_engine, world.run)
    assert org_id not in await identity_closing.due(relay_engine)
    # They were never told that it was refused, so they are not told of this
    assert "organization_deleted" not in {x.kind for x in await letters(world, who.email)}
