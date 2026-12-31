"""The event backbone. Nothing outside this file knows how events are stored.

emit      a module writes an event in the same transaction as its change
Relay     the single writer that gives each event a gap-free place in the log
Reader    handles each event at least once, with an effect that lands exactly once
"""

import asyncio
import json
from collections import Counter
from collections.abc import Sequence
from typing import Any, ClassVar, Literal
from uuid import UUID

import httpx
from pydantic import BaseModel, ConfigDict
from sqlalchemy import text
from sqlalchemy.exc import InterfaceError, OperationalError
from sqlalchemy.exc import TimeoutError as PoolTimeout
from sqlalchemy.ext.asyncio import AsyncEngine
from valkey.exceptions import ConnectionError as ValkeyConnectionError
from valkey.exceptions import TimeoutError as ValkeyTimeout

from core.kit.config import settings
from core.kit.db import Database, Module, Tx
from core.kit.logs import current_org, log, without_values
from core.kit.tracing import context_from, traceparent, tracer

Topic = Literal[
    "identity.events",
    "work.events",
    "time.events",
    "collab.events",
    "file.events",
    "notification.events",
    "audit.events",
    "ai.events",
]
# On events about a person that belong to no organization
NO_ORG = UUID(int=0)


class EventData(BaseModel):
    """What every event says. Never add titles, comment text or file names: readers fetch those
    with permission."""

    model_config = ConfigDict(extra="forbid")
    version: int
    changed: list[str] = []


class EventType[D: EventData](BaseModel):
    model_config = ConfigDict(frozen=True)
    name: str
    topic: Topic
    data: type[D]


REGISTRY: dict[str, EventType[Any]] = {}


def define[D: EventData](name: str, topic: Topic, data: type[D]) -> EventType[D]:
    if name in REGISTRY:
        raise ValueError(f"{name} is already defined")
    kind = EventType(name=name, topic=topic, data=data)
    REGISTRY[name] = kind
    return kind


class Envelope(BaseModel):
    """CloudEvents 1.0 with our extension attributes."""

    specversion: Literal["1.0"] = "1.0"
    id: UUID
    type: str
    source: str
    subject: str
    time: str
    datacontenttype: Literal["application/json"] = "application/json"
    partitionkey: str
    sequence: int
    orgid: UUID
    cellid: int
    actorid: UUID | None
    traceparent: str | None = None
    data: dict[str, Any]


async def emit[D: EventData](
    tx: Tx, kind: EventType[D], *, subject: UUID, key: UUID, data: D
) -> None:
    """`key` is the project, or the organization for events without one. It fixes the order.
    Outside any organization, it is the person."""
    await emit_many(tx, kind, key=key, items=[(subject, data)])


async def emit_many[D: EventData](
    tx: Tx, kind: EventType[D], *, key: UUID, items: Sequence[tuple[UUID, D]]
) -> None:
    """The same event about several subjects, in this order."""
    if not items:
        return
    common = {
        "type": kind.name,
        "source": f"/core/{tx.module.value}",
        "cellid": settings().cell,
        "actorid": str(tx.user_id) if tx.user_id else None,
        "traceparent": traceparent(),
    }
    await tx.conn.execute(
        text(
            "INSERT INTO events.outbox (org_id, topic, message_key, payload)"
            " VALUES (:org, :topic, :key, CAST(:payload AS jsonb))"
        ),
        [
            {
                "org": tx.org_id or NO_ORG,
                "topic": kind.topic,
                "key": str(key),
                "payload": json.dumps(
                    common | {"subject": str(subject), "data": data.model_dump(mode="json")}
                ),
            }
            for subject, data in items
        ],
    )


class Relay:
    def __init__(self, engine: AsyncEngine, *, batch: int = 500) -> None:
        self._engine, self._batch = engine, batch

    async def run_once(self) -> int:
        async with self._engine.connect() as conn:
            # Look before locking: a lock writes to disk, and this runs many times a second
            if not await conn.scalar(
                text("SELECT EXISTS (SELECT FROM events.outbox WHERE published_at IS NULL)")
            ):
                return 0
        async with self._engine.begin() as conn:
            # Locking the head makes this the only writer, so positions commit in order
            position = await conn.scalar(text("SELECT position FROM events.log_head FOR UPDATE"))
            assert position is not None  # noqa: S101
            rows = (
                await conn.execute(
                    text(
                        "SELECT id, org_id, topic, message_key, payload, created_at"
                        " FROM events.outbox WHERE published_at IS NULL ORDER BY id LIMIT :n"
                    ),
                    {"n": self._batch},
                )
            ).all()
            if not rows:
                return 0
            keys = Counter((r.org_id, r.message_key) for r in rows)
            seq: dict[tuple[UUID, str], int] = {}
            for (org, key), count in sorted(keys.items()):
                last = await conn.scalar(
                    text(
                        "INSERT INTO events.key_head (org_id, message_key, seq)"
                        " VALUES (:org, :key, :n) ON CONFLICT (org_id, message_key)"
                        " DO UPDATE SET seq = key_head.seq + excluded.seq RETURNING seq"
                    ),
                    {"org": org, "key": key, "n": count},
                )
                assert last is not None  # noqa: S101
                seq[org, key] = last - count
            out = []
            for r in rows:
                position += 1
                seq[r.org_id, r.message_key] += 1
                envelope = Envelope(
                    id=r.id,
                    time=r.created_at.isoformat(),
                    partitionkey=r.message_key,
                    sequence=seq[r.org_id, r.message_key],
                    orgid=r.org_id,
                    **r.payload,
                )
                with tracer.start_as_current_span(
                    f"relay {envelope.type}", context=context_from(envelope.traceparent)
                ):
                    pass  # Marks the moment in the trace; the work itself is done in batches
                out.append(
                    {
                        "position": position,
                        "id": r.id,
                        "org": r.org_id,
                        "topic": r.topic,
                        "key": r.message_key,
                        "seq": envelope.sequence,
                        "envelope": envelope.model_dump_json(),
                    }
                )
            await conn.execute(
                text(
                    "INSERT INTO events.event_log"
                    " (position, event_id, org_id, topic, message_key, key_seq, envelope)"
                    " VALUES (:position, :id, :org, :topic, :key, :seq, CAST(:envelope AS jsonb))"
                ),
                out,
            )
            await conn.execute(
                text("UPDATE events.outbox SET published_at = now() WHERE id = ANY(:ids)"),
                {"ids": [r.id for r in rows]},
            )
            await conn.execute(text("UPDATE events.log_head SET position = :p"), {"p": position})
            return len(rows)


# The other side is down, not the event at fault: wait and retry, never hold the event
TRANSIENT = (
    OSError,
    OperationalError,
    InterfaceError,
    PoolTimeout,
    httpx.TransportError,
    ValkeyConnectionError,
    ValkeyTimeout,
)


class Reader:
    """Subclass, set the class values and write `handle`. One instance per reader is active at a
    time; others wait in reserve."""

    name: ClassVar[str]
    topics: ClassVar[Sequence[Topic]]
    module: ClassVar[Module]
    retries: ClassVar[Sequence[float]] = (0.1, 0.5, 2.0)

    def __init__(self, relay_engine: AsyncEngine, db: Database, *, batch: int = 100) -> None:
        self._engine, self._db, self._batch = relay_engine, db, batch

    async def handle(self, tx: Tx, event: Envelope) -> None:
        raise NotImplementedError

    async def _apply(self, event: Envelope) -> None:
        async with self._db.transaction(
            self.module, org_id=event.orgid, user_id=event.actorid
        ) as tx:
            first = await tx.conn.scalar(
                text(
                    "INSERT INTO events.handled (reader, event_id) VALUES (:r, :e)"
                    " ON CONFLICT DO NOTHING RETURNING true"
                ),
                {"r": self.name, "e": event.id},
            )
            if first:
                await self.handle(tx, event)

    async def _process(self, event: Envelope) -> str | None:
        """Returns the error when the event keeps failing."""
        token = current_org.set(event.orgid)
        try:
            with tracer.start_as_current_span(
                f"{self.name} {event.type}", context=context_from(event.traceparent)
            ):
                for delay in (*self.retries, None):
                    try:
                        await self._apply(event)
                        return None
                    except TRANSIENT:
                        raise
                    except Exception as e:
                        if delay is None:
                            log.error(
                                "event held",
                                extra={"reader": self.name, "event": str(event.id)},
                                exc_info=True,
                            )
                            return without_values(f"{type(e).__name__}: {e}")[:2000]
                        await asyncio.sleep(delay)
        finally:
            current_org.reset(token)
        return None

    async def run_once(self) -> int:
        # A session lock without a transaction: rivals stay out for the whole batch, and vacuum is
        # not held back while handlers call other systems
        async with self._engine.connect() as raw:
            lock = await raw.execution_options(isolation_level="AUTOCOMMIT")
            key = {"r": f"reader:{self.name}"}
            if not await lock.scalar(
                text("SELECT pg_try_advisory_lock(hashtextextended(:r, 0))"), key
            ):
                return 0
            try:
                return await self._run_batch()
            finally:
                await lock.execute(text("SELECT pg_advisory_unlock(hashtextextended(:r, 0))"), key)

    async def _run_batch(self) -> int:
        async with self._engine.begin() as conn:
            await conn.execute(
                text(
                    "INSERT INTO events.reader_position (reader) VALUES (:r) ON CONFLICT DO NOTHING"
                ),
                {"r": self.name},
            )
            rows = (
                await conn.execute(
                    text(
                        "SELECT position, topic, envelope FROM events.event_log WHERE position >"
                        " (SELECT position FROM events.reader_position WHERE reader = :r)"
                        " ORDER BY position LIMIT :n"
                    ),
                    {"r": self.name, "n": self._batch},
                )
            ).all()
        done = None
        try:
            for r in rows:
                if r.topic in self.topics:
                    error = await self._process(Envelope.model_validate(r.envelope))
                    if error is not None:
                        await self._hold(r.envelope, error)
                done = r.position
        finally:
            # Once for all of them. After a crash some come again, and `handled` knows them
            if done is not None:
                await self._go_on_from(done)
        return len(rows)

    async def _hold(self, envelope: dict[str, Any], error: str) -> None:
        async with self._engine.begin() as conn:
            await conn.execute(
                text(
                    "INSERT INTO events.held (reader, event_id, envelope, error)"
                    " VALUES (:r, :e, CAST(:v AS jsonb), :error)"
                    " ON CONFLICT (reader, event_id) DO UPDATE SET error = excluded.error"
                ),
                {"r": self.name, "e": envelope["id"], "v": json.dumps(envelope), "error": error},
            )

    async def _go_on_from(self, position: int) -> None:
        async with self._engine.begin() as conn:
            await conn.execute(
                text(
                    "UPDATE events.reader_position SET position = :p, updated_at = now()"
                    " WHERE reader = :r AND position < :p"
                ),
                {"p": position, "r": self.name},
            )

    async def retry(self) -> int:
        """A scheduled job, so that nothing stays held once its cause has passed."""
        await self.replay_held()
        return 0

    async def replay_held(self) -> tuple[int, int]:
        """Try held events again. Returns how many worked and how many still fail."""
        async with self._engine.connect() as conn:
            rows = (
                await conn.execute(
                    text(
                        "SELECT envelope FROM events.held"
                        " WHERE reader = :r AND replayed_at IS NULL ORDER BY event_id"
                    ),
                    {"r": self.name},
                )
            ).all()
        worked = 0
        for r in rows:
            event = Envelope.model_validate(r.envelope)
            error = await self._process(event)
            async with self._engine.begin() as conn:
                await conn.execute(
                    text(
                        "UPDATE events.held SET error = coalesce(:error, error),"
                        " replayed_at = CASE WHEN :worked THEN now() END"
                        " WHERE reader = :r AND event_id = :e"
                    ),
                    {"error": error, "worked": error is None, "r": self.name, "e": event.id},
                )
            worked += error is None
        return worked, len(rows) - worked


async def clean_up(engine: AsyncEngine) -> None:
    """Keep 14 days of events, but never drop one a reader has yet to handle."""
    async with engine.begin() as conn:
        for statement in (
            "DELETE FROM events.event_log WHERE published_at < now() - interval '14 days'"
            " AND position <= (SELECT coalesce(min(position), 0) FROM events.reader_position)",
            "DELETE FROM events.outbox WHERE published_at < now() - interval '1 day'",
            "DELETE FROM events.held WHERE replayed_at < now() - interval '30 days'",
            "DELETE FROM events.handled WHERE handled_at < now() - interval '30 days'",
            "DELETE FROM kit.idempotency WHERE created_at < now() - interval '24 hours'",
        ):
            await conn.execute(text(statement))
