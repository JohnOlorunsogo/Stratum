"""A person's own data: a copy of it, and what is left when they delete their account (CMP-2)."""

from typing import Any

import httpx
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from core import operator
from core.identity.former import FORMER
from core.kit.config import settings
from core.kit.db import Module
from core.kit.events import Relay
from core.notification.following import ForgetPeople
from core.work.leaving import Leavers
from tests.world import Person, World, audited, letters


async def delete(who: Person, email: str | None = None) -> httpx.Response:
    return await who.http.post("/v1/me/deletion", json={"email": email or who.email})


async def holding(value: str) -> dict[str, int]:
    """Every column of every table that has this text in it, anywhere."""
    owner = create_async_engine(settings().owner_database_url)
    found = {}
    async with owner.begin() as conn:
        rows = await conn.execute(
            text(
                "SELECT n.nspname || '.' || c.relname AS name FROM pg_class c"
                " JOIN pg_namespace n ON n.oid = c.relnamespace"
                " WHERE c.relkind IN ('r', 'p') AND NOT c.relispartition AND n.nspname = ANY(:s)"
            ),
            {"s": [*map(str, Module), "kit", "events"]},
        )
        for table in [r.name for r in rows]:
            # The owner of a table is held back by its row security too, unless it says otherwise
            await conn.execute(text(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY"))
            n = await conn.scalar(
                text(f"SELECT count(*) FROM {table} t WHERE strpos(lower(t::text), :v) > 0"),
                {"v": value.lower()},
            )
            if n:
                found[table] = n
        await conn.rollback()
    await owner.dispose()
    return found


async def catch_up(world: World, relay_engine: AsyncEngine) -> None:
    while await Relay(relay_engine).run_once():
        pass
    leavers = Leavers(relay_engine, world.run.db)
    leavers.runtime = world.run
    for reader in (leavers, ForgetPeople(relay_engine, world.run.db)):
        while await reader.run_once():
            pass


async def test_nothing_says_who_they_were(world: World, relay_engine: AsyncEngine) -> None:
    org, before = await world.org("Keeps the work"), await world.org("Left long ago")
    who = await world.join(org, "member", "manager")
    await world.add(before, who)
    assert (await who.http.delete(f"{before.path}/members/{who.id}")).status_code == 204
    r = await before.owner.http.post(
        f"{before.path}/invitations", json={"email": who.email, "role": "member"}
    )
    assert r.status_code == 201, r.text
    r = await who.http.patch(f"{org.path}/tasks/{org.task['id']}", json={"title": "Mine"},
                             headers={"If-Match": '"1"'})  # fmt: skip
    assert r.status_code == 200, r.text
    assert set(await holding(who.email)) >= {"identity.user_account", "identity.invitation"}

    r = await delete(who, "someone@else.example")
    assert (r.status_code, r.json()["code"]) == (422, "wrong_email")
    r = await delete(who)
    assert r.status_code == 204, r.text
    assert (await who.http.get("/v1/me")).status_code == 401
    await catch_up(world, relay_engine)

    # Only the letter that says goodbye, until it is sent and cleaned away
    assert await holding(who.email) == {"identity.mail": 1}
    assert [x.kind for x in await letters(world, who.email)] == ["account_deleted"]
    async with world.run.db.transaction(Module.NOTIFICATION, org_id=org.id) as tx:
        for table in ("notice", "choice", "person"):
            assert not await tx.value(
                f"SELECT count(*) FROM notification.{table} WHERE user_id = :u",
                u=who.id,
            )

    # The work is still there, and says that someone did it
    r = await org.owner.http.get(f"{org.path}/tasks/{org.task['id']}/history")
    assert r.status_code == 200, r.text
    assert (await org.owner.http.get(f"{org.path}/tasks/{org.task['id']}")).json()["title"] == (
        "Mine"
    )
    async with world.run.db.transaction(Module.IDENTITY, org_id=org.id) as tx:
        name = await tx.value("SELECT name FROM identity.user_account WHERE id = :u", u=who.id)
    assert name == FORMER
    acts = [e["data"] for a, e in await audited(world, org) if a == "member.removed"]
    assert acts[-1]["detail"]["how"] == "account deleted"


async def test_the_address_is_free_again(world: World) -> None:
    org = await world.org("Starts over")
    who = await world.join(org)
    assert (await delete(who)).status_code == 204
    again = await world.signed_in(*await world.account("Again", email=who.email))
    assert again.id != who.id
    assert (await again.http.get("/v1/me")).json()["organizations"] == []


async def test_an_organization_keeps_an_owner(world: World) -> None:
    org = await world.org("Needs an owner")
    r = await delete(org.owner)
    assert (r.status_code, r.json()["code"]) == (409, "last_owner")
    assert [o["id"] for o in r.json()["organizations"]] == [str(org.id)]
    assert (await org.owner.http.get(f"{org.path}/projects")).status_code == 200

    name = (await org.owner.http.get("/v1/me")).json()["organizations"][0]["name"]
    r = await org.owner.http.post(f"{org.path}/closing", json={"name": name})
    assert r.status_code == 200, r.text
    assert (await delete(org.owner)).status_code == 204
    async with world.run.db.transaction(Module.IDENTITY, org_id=org.id) as tx:
        now = await tx.one("SELECT status FROM identity.organization WHERE id = :o", o=org.id)
    assert now is not None
    assert now.status == "closing"


async def test_one_that_never_opened_goes_with_its_only_owner(world: World) -> None:
    who = await world.person(domain="mailinator.com")
    org_id = (await who.http.post("/v1/orgs", json={"name": "Never opened"})).json()["id"]
    assert (await delete(who)).status_code == 204
    async with world.run.db.transaction(Module.IDENTITY, org_id=org_id) as tx:
        now = await tx.one(
            "SELECT status, closes_at FROM identity.organization WHERE id = :o", o=org_id
        )
    assert now is not None
    assert now.status == "closed"
    assert now.closes_at


async def test_whoever_cannot_sign_in_asks_us(world: World) -> None:
    org = await world.org("By request")
    who = await world.join(org)
    assert "Nobody" in await operator.main(["forget", "nobody@here.example"])
    assert "deleted" in await operator.main(["forget", who.email.upper()])
    assert await holding(who.email) == {"identity.mail": 1}
    assert (await who.http.get("/v1/me")).status_code == 401


async def copied(who: Person) -> Any:
    r = await who.http.get("/v1/me/copy")
    assert r.status_code == 200, r.text
    assert r.headers["cache-control"] == "no-store"
    return r.json()


async def test_a_copy_has_theirs_and_nothing_of_others(world: World) -> None:
    org, other = await world.org("Copied from"), await world.org("Asks for more")
    await world.throw_away(org)
    who = await world.join(org, "member", "manager")
    await world.add(other, who)
    said = {"type": "text", "text": "I will measure it"}
    say = {"type": "doc", "content": [{"type": "paragraph", "content": [said]}]}
    r = await who.http.post(f"{org.path}/comments", json={"task_id": org.task["id"], "body": say})
    assert r.status_code == 201, r.text
    async with world.run.db.transaction(Module.IDENTITY, org_id=other.id) as tx:
        await tx.run(
            "UPDATE identity.membership SET locked_at = now() WHERE org_id = :o AND user_id = :u",
            o=other.id, u=who.id,
        )  # fmt: skip

    mine = await copied(who)
    assert mine["account"][0]["email"] == who.email
    assert {w["kind"] for w in mine["ways_to_sign_in"]} >= {"totp"}
    assert not {"secret_hash", "sealed_secret", "public_key"} & set(mine["ways_to_sign_in"][0])
    here, there = sorted(mine["organizations"], key=lambda o: "left_out" in o)
    assert [c["body"] for c in here["comments"]] == ["I will measure it"]
    # Nothing of one that does not let them in right now
    assert set(there) == {"id", "name", "role", "left_out"}
    whole = str(mine)
    assert org.owner.email not in whole
    assert org.task["title"] not in whole

    # What the owner did is in theirs
    owner = await copied(org.owner)
    assert owner["organizations"][0]["hours"]
