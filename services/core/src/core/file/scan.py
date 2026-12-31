"""The check every version goes through before anyone can open it.

If the scanner does not answer, files wait. Nothing is let through unchecked."""

import asyncio
import contextlib
import hashlib
import struct
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from core.file import files
from core.file.base import BlockedFor, Checked
from core.file.files import key_of
from core.file.kinds import HEAD, drawn_as, is_program, kind_of
from core.kit.config import settings
from core.kit.db import Module
from core.kit.logs import log
from core.kit.runtime import Runtime
from core.kit.storage import Missing

# So that nothing hides on the seam between two parts
OVERLAP = 32 * 2**20
# A job that stops saying it is at work lost it: someone else may take it then
_HELD = 120


class ScannerError(Exception):
    pass


@dataclass
class Verdict:
    # What the scanner called it. Null when it found nothing
    names: list[str] = field(default_factory=list)
    parts: int = 0


class _Line:
    """One question to clamd: is there anything in what follows?"""

    def __init__(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self._reader, self._writer = reader, writer

    @classmethod
    async def open(cls) -> _Line:
        host, _, port = settings().scanner.rpartition(":")
        try:
            async with asyncio.timeout(5):
                line = cls(*await asyncio.open_connection(host, int(port)))
        except (OSError, TimeoutError) as e:
            raise ScannerError("the scanner does not answer") from e
        line._writer.write(b"zINSTREAM\0")
        return line

    async def send(self, piece: bytes) -> None:
        try:
            self._writer.write(struct.pack("!L", len(piece)) + piece)
            async with asyncio.timeout(120):
                await self._writer.drain()
        except (OSError, TimeoutError) as e:
            raise ScannerError("the scanner hung up") from e

    async def ask(self) -> str | None:
        """The name of what it found, or nothing."""
        try:
            self._writer.write(struct.pack("!L", 0))
            await self._writer.drain()
            # Longer than the scanner allows itself
            async with asyncio.timeout(900):
                answer = (await self._reader.readuntil(b"\0"))[:-1].decode(errors="replace")
        except (OSError, TimeoutError, asyncio.IncompleteReadError) as e:
            raise ScannerError("the scanner hung up") from e
        said = answer.removeprefix("stream: ")
        if said == "OK":
            return None
        if said.endswith(" FOUND"):
            return said.removesuffix(" FOUND")
        # Anything else is not a yes
        raise ScannerError(f"the scanner said {said[:100]!r}")

    async def close(self) -> None:
        self._writer.close()
        with contextlib.suppress(OSError):
            await self._writer.wait_closed()


async def look(
    pieces: AsyncIterator[bytes], see: Callable[[bytes], None], *, at_once: int,
    overlap: int = OVERLAP,
) -> Verdict:  # fmt: skip
    """All of it, in parts that overlap if it is more than the scanner takes at once."""
    verdict = Verdict(parts=1)
    line = await _Line.open()
    sent, tail = 0, bytearray()
    try:
        async for piece in pieces:
            see(piece)
            if sent + len(piece) > at_once:
                if name := await line.ask():
                    verdict.names.append(name)
                await line.close()
                line = await _Line.open()
                verdict.parts += 1
                await line.send(bytes(tail))
                sent = len(tail)
            await line.send(piece)
            sent += len(piece)
            tail += piece
            if len(tail) > overlap:
                del tail[:-overlap]
        if name := await line.ask():
            verdict.names.append(name)
    finally:
        await line.close()
    return verdict


def judge(verdict: Verdict) -> tuple[BlockedFor | None, Checked]:
    """Why it is blocked, if it is, and how far the check could look."""
    notes = {n for n in verdict.names if n.startswith("Heuristics.Encrypted")}
    limits = {n for n in verdict.names if n.startswith("Heuristics.Limits.Exceeded")}
    if set(verdict.names) - notes - limits:
        return "virus", "whole"
    if limits:
        # Often a small file that unpacks into an endless one
        return "too_complex", "whole"
    if notes:
        return None, "locked"
    return None, "parts" if verdict.parts > 1 else "whole"


async def take(
    engine: AsyncEngine, which: str, *, of: str = "file.version"
) -> tuple[UUID, UUID, int] | None:
    """The one that waits longest, for a while: whoever takes it says again and again that they are
    still at it. `of` is a table with a row for each version."""
    async with engine.begin() as conn:
        row = (
            await conn.execute(
                text(
                    # By itself, or it may be looked for again for each row, and another one found
                    f"WITH next AS MATERIALIZED (SELECT org_id, id FROM {of}"  # noqa: S608
                    f"   WHERE {which} AND next_try <= now() ORDER BY next_try LIMIT 1"
                    "   FOR UPDATE SKIP LOCKED)"
                    f" UPDATE {of} v SET next_try = now() + interval '{_HELD} s',"
                    " tries = v.tries + 1 FROM next WHERE v.org_id = next.org_id AND v.id = next.id"
                    " RETURNING v.org_id, v.id, v.tries"
                )
            )
        ).one_or_none()
    return (row.org_id, row.id, row.tries) if row else None


async def put_off(
    engine: AsyncEngine, org_id: UUID, version_id: UUID, seconds: float, *,
    of: str = "file.version",
) -> None:  # fmt: skip
    async with engine.begin() as conn:
        await conn.execute(
            text(
                f"UPDATE {of} SET next_try = now() + make_interval(secs => :s)"  # noqa: S608
                " WHERE org_id = :org AND id = :id"
            ),
            {"s": seconds, "org": org_id, "id": version_id},
        )


@contextlib.asynccontextmanager
async def at_work(
    engine: AsyncEngine, org_id: UUID, version_id: UUID, *, of: str = "file.version"
) -> AsyncIterator[None]:
    async def say_so() -> None:
        while True:
            await asyncio.sleep(_HELD / 4)
            await put_off(engine, org_id, version_id, _HELD, of=of)

    saying = asyncio.create_task(say_so())
    try:
        yield
    finally:
        saying.cancel()
        await asyncio.gather(saying, return_exceptions=True)


async def scan_next(engine: AsyncEngine, run: Runtime) -> int:
    """A job. Checks one version, and says whether there was one."""
    taken = await take(engine, "state = 'scanning'")
    if taken is None:
        return 0
    org_id, version_id, tries = taken
    try:
        async with at_work(engine, org_id, version_id):
            await _scan(run, org_id, version_id)
    except Exception as e:
        wait = min(5.0 * 2 ** min(tries, 10), 900.0)
        log.warning(
            "a file could not be checked yet",
            extra={"version": str(version_id), "retry_in": wait, "error": str(e)[:200]},
        )
        await put_off(engine, org_id, version_id, wait)
    return 1


async def _scan(run: Runtime, org_id: UUID, version_id: UUID) -> None:
    async with run.db.transaction(Module.FILE, org_id=org_id) as tx:
        v = await tx.one(
            "SELECT name, size FROM file.version"
            " WHERE org_id = :org AND id = :id AND state = 'scanning'",
            org=org_id, id=version_id,
        )  # fmt: skip
    if v is None:
        return
    head, digest = bytearray(), hashlib.sha256()

    def see(piece: bytes) -> None:
        digest.update(piece)
        if len(head) < HEAD:
            head.extend(piece[: HEAD - len(head)])

    why: BlockedFor | None
    checked: Checked = "whole"
    try:
        verdict = await look(
            run.storage.read(key_of(org_id, version_id)), see, at_once=settings().scan_at_once
        )
    except Missing:
        why = "lost"
    else:
        why, checked = judge(verdict)
        if why:
            log.warning(
                "a file was blocked", extra={"version": str(version_id), "found": verdict.names}
            )
        elif is_program(v.name, bytes(head)):
            why = "program"
    kind = kind_of(v.name, bytes(head))
    async with run.db.transaction(Module.FILE, org_id=org_id) as tx:
        if why:
            await files.found_bad(tx, version_id, why)
        else:
            await files.found_clean(
                tx, version_id, kind=kind, checksum=digest.digest(), checked=checked,
                draw=drawn_as(kind, v.size) is not None,
            )  # fmt: skip
