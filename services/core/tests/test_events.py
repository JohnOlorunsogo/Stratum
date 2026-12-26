import asyncio
from uuid import UUID, uuid7

import pytest
from sqlalchemy import text
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncEngine

from core.kit import events
from core.kit.db import Database, Module, Tx
from core.kit.events import Envelope, EventData, Reader, Relay

THING = events.define("work.test_thing.changed", "work.events", EventData)


async def change(db: Database, org: UUID, key: UUID, version: int = 1) -> UUID:
    subject = uuid7()
    async with db.transaction(Module.WORK, org_id=org, user_id=uuid7()) as tx:
        await events.emit(tx, THING, subject=subject, key=key, data=EventData(version=version))
    return subject


async def drain(relay: Relay) -> None:
    while await relay.run_once():
        pass


async def logged(engine: AsyncEngine, org: UUID) -> list[Envelope]:
    async with engine.connect() as conn:
        rows = await conn.execute(
            text("SELECT envelope FROM events.event_log WHERE org_id = :o ORDER BY position"),
            {"o": org},
        )
        return [Envelope.model_validate(r.envelope) for r in rows]


def reader(name: str, relay_engine: AsyncEngine, db: Database, handle: object) -> Reader:
    kind = type(
        "R",
        (Reader,),
        {
            "name": f"{name}-{uuid7()}",
            "topics": ["work.events"],
            "module": Module.WORK,
            "retries": (0.0,),
            "handle": handle,
        },
    )
    return kind(relay_engine, db)  # type: ignore[no-any-return]


async def read_all(r: Reader) -> None:
    while await r.run_once():
        pass


async def test_a_rolled_back_change_leaves_no_event(
    db: Database, relay_engine: AsyncEngine
) -> None:
    org = uuid7()
    with pytest.raises(RuntimeError):
        async with db.transaction(Module.WORK, org_id=org) as tx:
            await events.emit(tx, THING, subject=uuid7(), key=org, data=EventData(version=1))
            raise RuntimeError
    await drain(Relay(relay_engine))
    assert await logged(relay_engine, org) == []


async def test_events_cannot_be_written_for_another_organization(db: Database) -> None:
    with pytest.raises(Exception, match="row-level security"):
        async with db.transaction(Module.WORK, org_id=uuid7()) as tx:
            tx.org_id = uuid7()
            await events.emit(tx, THING, subject=uuid7(), key=uuid7(), data=EventData(version=1))


async def test_rival_relays_publish_each_event_once_with_gap_free_numbers(
    db: Database, relay_engine: AsyncEngine
) -> None:
    org, keys = uuid7(), [uuid7(), uuid7()]
    relays = [Relay(relay_engine, batch=7) for _ in range(3)]

    async def write() -> None:
        await asyncio.gather(*(change(db, org, keys[i % 2]) for i in range(60)))

    await asyncio.gather(write(), *(r.run_once() for _ in range(5) for r in relays))
    await drain(relays[0])
    found = await logged(relay_engine, org)
    assert len(found) == len({e.id for e in found}) == 60
    for key in keys:
        assert [e.sequence for e in found if e.partitionkey == str(key)] == list(range(1, 31))


async def test_killing_the_relay_mid_write_loses_nothing(
    db: Database, relay_engine: AsyncEngine
) -> None:
    org = uuid7()
    subjects = [await change(db, org, org) for _ in range(20)]
    # End the relay's connection after it has written to the log but before it commits
    async with relay_engine.connect() as conn:
        pid = await conn.scalar(text("SELECT pg_backend_pid()"))
        await conn.execute(text("SELECT position FROM events.log_head FOR UPDATE"))
        await conn.execute(
            text("UPDATE events.outbox SET published_at = now() WHERE org_id = :o"), {"o": org}
        )
        async with relay_engine.connect() as killer:
            await killer.execute(text("SELECT pg_terminate_backend(:p)"), {"p": pid})
        with pytest.raises(OperationalError):
            await conn.execute(text("SELECT 1"))
        await conn.invalidate()
    await drain(Relay(relay_engine))
    assert [UUID(e.subject) for e in await logged(relay_engine, org)] == subjects


async def test_a_reader_that_crashes_after_its_effect_does_not_repeat_it(
    db: Database, relay_engine: AsyncEngine
) -> None:
    org = uuid7()
    seen: list[UUID] = []

    async def handle(self: Reader, tx: Tx, event: Envelope) -> None:
        if event.orgid == org:
            seen.append(event.id)

    r = reader("crash", relay_engine, db, handle)
    for _ in range(3):
        await change(db, org, org)
    await drain(Relay(relay_engine))
    await read_all(r)
    # The crash: effects are saved, the position is not
    async with relay_engine.begin() as conn:
        await conn.execute(
            text("UPDATE events.reader_position SET position = 0 WHERE reader = :r"), {"r": r.name}
        )
    await read_all(r)
    assert len(seen) == 3


async def test_a_failing_event_is_held_and_can_be_replayed(
    db: Database, relay_engine: AsyncEngine
) -> None:
    org = uuid7()
    bad = await change(db, org, org)
    good = await change(db, org, org)
    broken, seen = True, []

    async def handle(self: Reader, tx: Tx, event: Envelope) -> None:
        if event.orgid != org:
            return
        if broken and event.subject == str(bad):
            raise ValueError("cannot read this")
        seen.append(UUID(event.subject))

    r = reader("held", relay_engine, db, handle)
    await drain(Relay(relay_engine))
    await read_all(r)
    assert seen == [good]
    assert await r.replay_held() == (0, 1)
    broken = False
    assert await r.replay_held() == (1, 0)
    assert await r.replay_held() == (0, 0)
    assert seen == [good, bad]


async def test_an_outage_pauses_the_reader_and_holds_nothing(
    db: Database, relay_engine: AsyncEngine
) -> None:
    org = uuid7()
    await change(db, org, org)
    down, seen = True, []

    async def handle(self: Reader, tx: Tx, event: Envelope) -> None:
        if event.orgid != org:
            return
        if down:
            raise ConnectionRefusedError
        seen.append(event.id)

    r = reader("outage", relay_engine, db, handle)
    await drain(Relay(relay_engine))
    with pytest.raises(ConnectionRefusedError):
        await read_all(r)
    down = False
    await read_all(r)
    assert len(seen) == 1
    assert await r.replay_held() == (0, 0)


async def test_only_one_instance_of_a_reader_works_at_a_time(
    db: Database, relay_engine: AsyncEngine
) -> None:
    org = uuid7()
    started, release, seen = asyncio.Event(), asyncio.Event(), []

    async def handle(self: Reader, tx: Tx, event: Envelope) -> None:
        if event.orgid == org:
            started.set()
            await release.wait()
            seen.append(event.sequence)

    first = reader("rival", relay_engine, db, handle)
    second = type(first)(relay_engine, db)
    await drain(Relay(relay_engine))
    await read_all(first)
    for _ in range(3):
        await change(db, org, org)
    await drain(Relay(relay_engine))
    working = asyncio.create_task(first.run_once())
    await started.wait()
    assert await second.run_once() == 0
    release.set()
    await working
    assert seen == [1, 2, 3]
