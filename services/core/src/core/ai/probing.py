"""Finds out what a connected model can do, by trying. Only the AI worker does this.

Models differ widely, small local ones above all, and what a box can do changes with its settings.
So nobody has to know or say what their model can: features open by what it showed here.
"""

import asyncio
import contextlib
import random
import re
import secrets
import struct
import zlib
from base64 import b64encode
from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from core.ai.asking import ask
from core.ai.gate import is_on
from core.ai.probes import Checks, Found, ask_for, last_verdict, level_of
from core.ai.talk import (
    Answer,
    ModelError,
    Picture,
    Question,
    Result,
    Results,
    Said,
    Tool,
    Turn,
    Why,
)
from core.kit.db import Module
from core.kit.logs import log
from core.kit.runtime import Runtime

# A feature has no more than this for one answer either
_PATIENCE = 120.0
# What the tests used is shown under this name
FEATURE = "model_test"
# Less than it takes until operators hear that a job is silent
_ALL_OF_IT = 900.0
_TRIES = 3
# A worker that stops saying it is at work lost its test: another one may take it then
_HELD = 120
_LONG_EVERY = timedelta(days=7)
# In characters. Plain words like these take well over three to a token. With the room for the
# answer, both stay within what probes.SHORT and LONG promise, so a box with just that much passes
_SHORT_TEXT, _LONG_TEXT = 45_000, 200_000
_ROOM = 2000
_RULES = "You help a team with its projects. Answer briefly and only from what you are given."

type Ask = Callable[[Question], Awaitable[Answer]]


class _Task(BaseModel):
    title: str
    state: Literal["open", "done"]
    days_late: int | None


class _Status(BaseModel):
    summary: str = Field(min_length=1)
    on_track: bool
    tasks: list[_Task] = Field(min_length=1)


class _Lookup(BaseModel):
    task: Literal["K-17", "K-21"]


_LOOK_UP = Tool("look_up_order", "Gives the order number that belongs to a task", _Lookup)
_COLORS = {"red": (220, 20, 20), "green": (20, 160, 40), "blue": (20, 50, 220)}


def _number() -> str:
    """Made anew each time, so it can only come from what the model was given."""
    return str(secrets.randbelow(900_000) + 100_000)


def _says(answer: Answer, number: str) -> bool:
    # Some write 482,719 or 482 719
    return answer.ended == "done" and number in re.sub(r"(?<=\d)[ ,.](?=\d)", "", answer.text)


def long_text(length: int, number: str) -> str:
    """A list as a project might have it, with one fact near its beginning."""
    chance = random.Random(17)  # noqa: S311
    lines: list[str] = []
    size = n = 0
    while size < length:
        n += 1
        lines.append(
            f"{n}. {chance.choice(['Draw', 'Check', 'Order', 'Print', 'Rewrite', 'Measure'])} the"
            f" {chance.choice(['entrance', 'menu', 'floor plan', 'poster', 'sign', 'model'])} for"
            f" {chance.choice(['the museum', 'the bakery', 'the school', 'the station'])}:"
            f" {chance.choice(['open', 'done', 'waiting for the client'])}, due in"
            f" week {chance.randrange(1, 52)}, {chance.randrange(1, 40)} hours."
        )
        size += len(lines[-1]) + 1
        if n == 5:
            lines.append(f"Note: the paint for the workshop has the order number {number}.")
    return "\n".join(lines)


def picture(left: str, right: str, side: int = 64) -> str:
    """A PNG of two halves, each in one color."""

    def part(kind: bytes, data: bytes) -> bytes:
        crc = struct.pack(">I", zlib.crc32(kind + data))
        return struct.pack(">I", len(data)) + kind + data + crc

    row = b"\0" + bytes(_COLORS[left]) * (side // 2) + bytes(_COLORS[right]) * (side // 2)
    return b64encode(
        b"\x89PNG\r\n\x1a\n"
        + part(b"IHDR", struct.pack(">IIBBBBB", side, side, 8, 2, 0, 0, 0))
        + part(b"IDAT", zlib.compress(row * side))
        + part(b"IEND", b"")
    ).decode()


class Trial:
    """One test of one model. Each part is given two chances: chance is a part of how they work."""

    def __init__(self, ask: Ask) -> None:
        self._ask = ask
        self.read = self.written = 0

    async def _say(
        self, *turns: Turn, tools: tuple[Tool, ...] = (), shape: type[BaseModel] | None = None
    ) -> Answer:
        got = await self._ask(Question(_RULES, turns, _ROOM, tools, shape))
        if got.tokens:
            self.read += got.tokens.read
            self.written += got.tokens.written
        return got

    async def talks(self) -> None:
        """Raises when there is no talking to it at all: then nothing is said about what it can."""
        got = await self._say(Said("Are you there? Answer with one word."))
        if not got.usable:
            raise ModelError("question")

    async def _can(self, part: Callable[[], Awaitable[bool]]) -> Found:
        found: Found = "no"
        for _ in range(2):
            try:
                if await part():
                    return "yes"
                found = "no"
            except ModelError as e:
                if e.why == "slow":
                    found = "slow"
                elif e.why in ("question", "down", "odd"):
                    # Some boxes fail at what they cannot do instead of saying so. If it still
                    # talks, it was that. If not, it is really down, and this raises
                    await self.talks()
                    found = "no"
                else:
                    raise
        return found

    async def _shape(self) -> bool:
        got = await self._say(
            Said(
                "Sum up where this project stands. Tasks: the poster is done. The menu is open and"
                " three days late. The sign is open and due next week."
            ),
            shape=_Status,
        )
        return got.shaped is not None

    async def _remembers(self, length: int) -> bool:
        number = _number()
        got = await self._say(
            Said(
                f"{long_text(length, number)}\n\nWhat is the order number of the paint for the"
                " workshop? Answer with the number only."
            )
        )
        return _says(got, number)

    async def _tools(self) -> bool:
        number = _number()
        turns: list[Turn] = [
            Said("Which order number belongs to task K-17? Look it up, then answer.")
        ]
        looked = False
        for _ in range(3):
            got = await self._say(*turns, tools=(_LOOK_UP,))
            if got.ended != "tools":
                return looked and _says(got, number)
            results = []
            for call in got.calls:
                try:
                    right = (
                        call.name == _LOOK_UP.name
                        and _Lookup.model_validate(call.arguments).task == "K-17"
                    )
                except ValidationError:
                    right = False
                looked = looked or right
                said = f"The order number is {number}." if right else "Nothing found."
                results.append(Result(call.id, said, failed=not right))
            turns += [got, Results(tuple(results))]
        return False

    async def _pictures(self) -> bool:
        left, right = secrets.SystemRandom().sample(sorted(_COLORS), 2)
        got = await self._say(
            Said(
                "This picture has two halves. Name the color of the left half, then that of the"
                " right half, in two words.",
                (Picture("image/png", picture(left, right)),),
            )
        )
        seen = re.findall("|".join(_COLORS), got.text.lower())
        return got.ended == "done" and seen == [left, right]

    async def run(self, known_long: Found | None = None) -> Checks:
        """From what matters most to what matters least. Ends at the first that decides the level,
        because each costs the customer something. `known_long` spares the most expensive one."""
        c = Checks()
        await self.talks()
        c.shape = await self._can(self._shape)
        if c.shape != "yes":
            return c
        c.memory = await self._can(lambda: self._remembers(_SHORT_TEXT))
        if c.memory != "yes":
            return c
        c.tools = await self._can(self._tools)
        if c.tools != "yes":
            return c
        c.long_memory = known_long or await self._can(lambda: self._remembers(_LONG_TEXT))
        if c.long_memory == "yes":
            c.pictures = await self._can(self._pictures)
        return c


# --- the jobs -------------------------------------------------------------------


async def ask_for_due(engine: AsyncEngine, run: Runtime, *, night: bool | None = None) -> int:
    """A job. Each model once a night, by UTC, and one that was never tested at once: AI may have
    been off when it was added."""
    if night is None:
        night = datetime.now(UTC).hour < 5
    async with engine.connect() as conn:
        due = (
            await conn.execute(
                text(
                    "SELECT c.org_id, c.id, p.ended_at FROM ai.connection c"
                    " LEFT JOIN LATERAL (SELECT max(ended_at) AS ended_at,"
                    "   bool_or(ended_at IS NULL) AS waits FROM ai.probe"
                    "   WHERE org_id = c.org_id AND connection_id = c.id) p ON true"
                    " WHERE p.waits IS NOT TRUE AND (p.ended_at IS NULL"
                    "   OR (:night AND p.ended_at < now() - interval '12 hours'))"
                    " ORDER BY c.org_id"
                ),
                {"night": night},
            )
        ).all()
    on: dict[UUID, bool] = {}
    for org_id, connection_id, tested in due:
        if org_id not in on:
            on[org_id] = await is_on(run, org_id)
        if on[org_id]:
            async with run.db.transaction(Module.AI, org_id=org_id) as tx:
                # It may have been removed since
                if await tx.value(
                    "SELECT true FROM ai.connection WHERE org_id = :org AND id = :id FOR KEY SHARE",
                    org=org_id, id=connection_id,
                ):  # fmt: skip
                    await ask_for(tx, connection_id, "nightly" if tested else "added")
    return 0


async def forget_old(engine: AsyncEngine) -> int:
    """A job. Without a test for so long, a model is tested anew before anything uses it."""
    async with engine.begin() as conn:
        await conn.execute(text("DELETE FROM ai.probe WHERE ended_at < now() - interval '90 days'"))
    return 0


async def _take(engine: AsyncEngine) -> tuple[UUID, UUID, UUID, int] | None:
    """The one that waits longest, of an organization for which no other is being made: one with ten
    slow models must not hold up the others."""
    async with engine.begin() as conn:
        # Two at once would each find that none is being made
        await conn.execute(text("SELECT pg_advisory_xact_lock(50, 2)"))
        row = (
            await conn.execute(
                text(
                    # By itself, or it may be looked for again for each row, and another one found
                    "WITH next AS MATERIALIZED (SELECT p.org_id, p.id"  # noqa: S608
                    "   FROM ai.probe p WHERE p.ended_at IS NULL AND p.next_try <= now()"
                    "    AND coalesce(p.held_until, '-infinity') < now()"
                    "    AND NOT EXISTS (SELECT FROM ai.probe o WHERE o.org_id = p.org_id"
                    "      AND o.ended_at IS NULL AND o.held_until > now())"
                    "   ORDER BY p.next_try LIMIT 1 FOR UPDATE SKIP LOCKED)"
                    f" UPDATE ai.probe p SET held_until = now() + interval '{_HELD} s',"
                    " tries = p.tries + 1 FROM next WHERE p.org_id = next.org_id AND p.id = next.id"
                    " RETURNING p.org_id, p.id, p.connection_id, p.tries"
                )
            )
        ).one_or_none()
    return (row.org_id, row.id, row.connection_id, row.tries) if row else None


async def _hold(
    engine: AsyncEngine, org_id: UUID, probe_id: UUID, held: float, wait: float
) -> None:
    async with engine.begin() as conn:
        await conn.execute(
            text(
                "UPDATE ai.probe SET held_until = now() + make_interval(secs => :held),"
                " next_try = now() + make_interval(secs => :wait)"
                " WHERE org_id = :org AND id = :id AND ended_at IS NULL"
            ),
            {"held": held, "wait": wait, "org": org_id, "id": probe_id},
        )


@contextlib.asynccontextmanager
async def _at_work(engine: AsyncEngine, org_id: UUID, probe_id: UUID) -> AsyncIterator[None]:
    async def say_so() -> None:
        while True:
            await asyncio.sleep(_HELD / 4)
            await _hold(engine, org_id, probe_id, _HELD, 0)

    saying = asyncio.create_task(say_so())
    try:
        yield
    finally:
        saying.cancel()
        await asyncio.gather(saying, return_exceptions=True)


async def try_next(engine: AsyncEngine, run: Runtime) -> int:
    """A job. Makes one test, and says whether there was one."""
    taken = await _take(engine)
    if taken is None:
        return 0
    org_id, probe_id, connection_id, tries = taken

    async def say(q: Question) -> Answer:
        return await ask(run, org_id, connection_id, q, feature=FEATURE, seconds=_PATIENCE)

    trial = Trial(say)
    if tries > 2 * _TRIES:
        # It was begun again and again and never came to an end, each time at the customer's cost
        log.error("a test of a model never ends", extra={"probe": str(probe_id)})
        await _finish(run, org_id, probe_id, trial, failed="down")
        return 1
    why: Why
    try:
        async with _at_work(engine, org_id, probe_id), asyncio.timeout(_ALL_OF_IT):
            await _test(run, org_id, probe_id, connection_id, trial)
        return 1
    except ModelError as e:
        why, wait = e.why, e.wait
    except TimeoutError:
        why, wait = "slow", None
    if why == "off":
        # Nothing was found out. It is tested once AI is on again
        async with run.db.transaction(Module.AI, org_id=org_id) as tx:
            await tx.run(
                "DELETE FROM ai.probe WHERE org_id = :org AND id = :id", org=org_id, id=probe_id
            )
    elif why in ("busy", "slow", "down") and tries < _TRIES:
        await _hold(engine, org_id, probe_id, 0, wait or 60 * 5 ** (tries - 1))
    else:
        log.info("a model could not be tested", extra={"probe": str(probe_id), "why": why})
        await _finish(run, org_id, probe_id, trial, failed=why)
    return 1


async def _test(
    run: Runtime, org_id: UUID, probe_id: UUID, connection_id: UUID, trial: Trial
) -> None:
    async with run.db.transaction(Module.AI, org_id=org_id) as tx:
        why = await tx.value(
            "SELECT why FROM ai.probe WHERE org_id = :org AND id = :id", org=org_id, id=probe_id
        )
        last, long_at = await last_verdict(tx, connection_id)
    recent = long_at is not None and long_at > datetime.now(UTC) - _LONG_EVERY
    known = last.long_memory if why == "nightly" and recent else None
    found = await trial.run(known)
    if found.long_memory is None:
        long_at = None
    elif known is None:
        long_at = datetime.now(UTC)
    await _finish(run, org_id, probe_id, trial, found=found, long_at=long_at)


async def _finish(
    run: Runtime, org_id: UUID, probe_id: UUID, trial: Trial, *, found: Checks | None = None,
    long_at: datetime | None = None, failed: Why | None = None,
) -> None:  # fmt: skip
    checks = found or Checks()
    async with run.db.transaction(Module.AI, org_id=org_id) as tx:
        await tx.run(
            "UPDATE ai.probe SET ended_at = now(), held_until = NULL, level = :level,"
            "  failed = :failed, shape = :shape, memory = :memory, tools = :tools,"
            "  long_memory = :long_memory, pictures = :pictures, long_at = :long_at,"
            "  tokens_read = :read, tokens_written = :written"
            " WHERE org_id = :org AND id = :id AND ended_at IS NULL",
            level=level_of(found) if found else None, failed=failed, long_at=long_at,
            read=trial.read, written=trial.written, org=org_id, id=probe_id, **checks.model_dump(),
        )  # fmt: skip
