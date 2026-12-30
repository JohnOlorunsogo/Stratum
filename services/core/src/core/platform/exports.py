"""All that an organization has, in one ZIP: every table as JSON and as CSV, and every file.

Background makes it, writing straight into the storage, so its size does not matter. When it is
interrupted, it begins again.
"""

import asyncio
import json
import re
import time
import zipfile
from collections.abc import AsyncIterator, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from tempfile import SpooledTemporaryFile
from typing import IO, Any, Literal
from uuid import UUID, uuid7

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from core.ai.public import TAKING as AI
from core.collaboration.public import TAKING as COLLABORATION
from core.file.public import TAKING as FILE
from core.file.public import stored, version_bytes
from core.identity.public import TAKING as IDENTITY
from core.identity.public import export_finished, org_name
from core.kit import sheets
from core.kit.db import Module, Tx
from core.kit.errors import Problem, not_found
from core.kit.logs import log
from core.kit.rich_text import plain
from core.kit.runtime import Runtime
from core.kit.storage import Missing, Part, Storage, StorageError
from core.kit.taking import Table, Taking, pages
from core.notification.public import TAKING as NOTIFICATION
from core.platform.taking import TAKING as PLATFORM
from core.time_budget.public import TAKING as TIME_BUDGET
from core.work.public import TAKING as WORK

# People and projects first, because the others are given their names
TAKINGS: tuple[Taking, ...] = (
    IDENTITY, WORK, TIME_BUDGET, COLLABORATION, FILE, PLATFORM, NOTIFICATION, AI,
)  # fmt: skip
KEPT = timedelta(days=7)
MOST_A_DAY = 5
# Each can be as large as all files together
MOST_READY = 2
TRIES = 3
# An export whose maker said nothing for this long is taken over
SILENT = "2 minutes"
OPEN_SECONDS = 120
IN_MEMORY = 10_000_000
PART = 16_000_000
MOST_PARTS = 9_000  # of the 10,000 that S3 allows

State = Literal["waiting", "making", "ready", "failed", "gone"]


class WholeExport(BaseModel):
    id: UUID
    state: State
    asked_by: UUID
    asked_by_name: str | None = None
    asked_at: datetime
    finished_at: datetime | None
    expires_at: datetime | None
    size: int | None


_VIEW = "SELECT id, state, asked_by, asked_at, finished_at, expires_at, size FROM"
_VIEW += " platform.whole_export WHERE org_id = :org"


def key_of(org_id: UUID, export_id: UUID) -> str:
    return f"{org_id}/exports/{export_id}"


async def listed(tx: Tx) -> list[WholeExport]:
    rows = await tx.all(f"{_VIEW} ORDER BY asked_at DESC LIMIT 10", org=tx.org_id)
    return [WholeExport.model_validate(r, from_attributes=True) for r in rows]


async def get(tx: Tx, export_id: UUID) -> WholeExport:
    row = await tx.one(f"{_VIEW} AND id = :id FOR UPDATE", org=tx.org_id, id=export_id)
    if row is None:
        raise not_found()
    return WholeExport.model_validate(row, from_attributes=True)


async def check_free(tx: Tx) -> None:
    now = await tx.one(
        "SELECT count(*) FILTER (WHERE state IN ('waiting', 'making')) AS busy,"
        " count(*) FILTER (WHERE state = 'ready' AND expires_at > now()) AS ready,"
        " count(*) FILTER (WHERE asked_at > now() - interval '1 day') AS today"
        " FROM platform.whole_export WHERE org_id = :org",
        org=tx.org_id,
    )
    assert now is not None  # noqa: S101
    if now.busy:
        raise Problem(409, "export_under_way", "An export is being made already")
    if now.ready >= MOST_READY:
        raise Problem(409, "exports_there", "Remove one of the exports that are there first")
    if now.today >= MOST_A_DAY:
        raise Problem(429, "too_many_exports", "That was the last one for today. Try tomorrow")


async def ask(tx: Tx) -> WholeExport:
    await tx.run("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))", k=f"export:{tx.org_id}")
    await check_free(tx)
    export_id = uuid7()
    await tx.run(
        "INSERT INTO platform.whole_export (org_id, id, asked_by) VALUES (:org, :id, :by)",
        org=tx.org_id, id=export_id, by=tx.user_id,
    )  # fmt: skip
    return await get(tx, export_id)


async def forget(run: Runtime, tx: Tx, export_id: UUID) -> None:
    """Erases it, also while it is being made."""
    before = await get(tx, export_id)
    if before.state == "gone":
        return
    assert tx.org_id is not None  # noqa: S101
    await tx.run(
        "UPDATE platform.whole_export SET state = 'gone', expires_at = now()"
        " WHERE org_id = :org AND id = :id",
        org=tx.org_id, id=export_id,
    )  # fmt: skip
    # Its maker, if there is one, finds out by itself and drops what it sent
    await run.storage.drop(key_of(tx.org_id, export_id))


# --- the jobs -----------------------------------------------------------------

_DUE = (
    "(state = 'waiting' AND (alive_at IS NULL OR alive_at < now() - interval '1 minute' * tries)"
    f" OR state = 'making' AND alive_at < now() - interval '{SILENT}')"
)


async def make_next(relay_engine: AsyncEngine, run: Runtime) -> int:
    """A job. Makes one that is due."""
    async with relay_engine.connect() as conn:
        found = (
            await conn.execute(
                text(
                    f"SELECT org_id, id FROM platform.whole_export WHERE {_DUE}"  # noqa: S608
                    " ORDER BY asked_at LIMIT 1"
                )
            )
        ).one_or_none()
    if found is None:
        return 0
    async with run.db.transaction(Module.PLATFORM, org_id=found.org_id) as tx:
        mine = await tx.one(
            "WITH before AS (SELECT handle FROM platform.whole_export"  # noqa: S608
            f"   WHERE org_id = :org AND id = :id AND {_DUE} FOR UPDATE)"
            " UPDATE platform.whole_export w SET state = 'making', tries = tries + 1,"
            "   alive_at = now(), handle = NULL"
            " FROM before WHERE w.org_id = :org AND w.id = :id"
            " RETURNING w.tries, w.asked_by, before.handle",
            org=found.org_id, id=found.id,
        )  # fmt: skip
    if mine is None:
        return 1  # Someone else was faster
    key = key_of(found.org_id, found.id)
    try:
        if mine.handle:
            await run.storage.drop(key, mine.handle)
        if mine.tries > TRIES:
            raise RuntimeError("it was interrupted too often")
        size = await _make(run, found.org_id, found.id, key)
    except _Unwanted:
        return 1
    except Exception:
        last = mine.tries >= TRIES
        log.exception("an export failed", extra={"export": str(found.id), "last": last})
        await _end(run, found.org_id, found.id, "failed" if last else "waiting")
        if last:
            await export_finished(run, found.org_id, mine.asked_by, good=False)
        return 1
    if await _end(run, found.org_id, found.id, "ready", size=size):
        await export_finished(run, found.org_id, mine.asked_by, good=True)
    else:
        await run.storage.drop(key)
    return 1


async def _end(
    run: Runtime, org_id: UUID, export_id: UUID, state: State, *, size: int | None = None
) -> bool:
    async with run.db.transaction(Module.PLATFORM, org_id=org_id) as tx:
        return bool(
            await tx.run(
                "UPDATE platform.whole_export SET state = CAST(:state AS text), alive_at = now(),"
                " handle = NULL, size = :size,"
                " finished_at = CASE WHEN :state = 'waiting' THEN NULL ELSE now() END,"
                " expires_at = CASE WHEN :state = 'ready' THEN now() + :kept END"
                " WHERE org_id = :org AND id = :id AND state = 'making'",
                state=state, size=size, kept=KEPT, org=org_id, id=export_id,
            )
        )  # fmt: skip


async def forget_old(relay_engine: AsyncEngine, run: Runtime) -> int:
    """A job. Erases those whose time is over."""
    async with relay_engine.connect() as conn:
        rows = (
            await conn.execute(
                text(
                    "SELECT org_id, id FROM platform.whole_export"
                    " WHERE state = 'ready' AND expires_at < now() LIMIT 100"
                )
            )
        ).all()
    for r in rows:
        async with run.db.transaction(Module.PLATFORM, org_id=r.org_id) as tx:
            await forget(run, tx, r.id)
    return len(rows)


# --- making one ---------------------------------------------------------------


class _Unwanted(Exception):
    """Someone removed it meanwhile."""


class _Held:
    """Where the ZIP is written to. It is never read back, so what was sent can be let go."""

    def __init__(self) -> None:
        self.bytes = bytearray()
        self.size = 0

    def write(self, more: Any) -> int:
        self.bytes += more
        self.size += len(more)
        return len(more)

    def tell(self) -> int:
        return self.size

    def flush(self) -> None: ...


@dataclass
class _Sending:
    run: Runtime
    org_id: UUID
    export_id: UUID
    key: str
    handle: str
    part_size: int
    held: _Held = field(default_factory=_Held)
    parts: list[Part] = field(default_factory=list)
    said: float = 0.0

    async def pour(self, *, last: bool = False) -> None:
        """Sends what fills a part, and says that this is still going on."""
        while len(self.held.bytes) >= self.part_size or (last and self.held.bytes):
            piece = bytes(self.held.bytes[: self.part_size])
            del self.held.bytes[: self.part_size]
            self.parts.append(await self._send(len(self.parts) + 1, piece))
        if time.monotonic() - self.said > 15:
            await self.live()

    async def live(self) -> None:
        async with self.run.db.transaction(Module.PLATFORM, org_id=self.org_id) as tx:
            wanted = await tx.run(
                "UPDATE platform.whole_export SET alive_at = now(), handle = :handle"
                " WHERE org_id = :org AND id = :id AND state = 'making'"
                "   AND (handle IS NULL OR handle = :handle)",
                org=self.org_id, id=self.export_id, handle=self.handle,
            )  # fmt: skip
        if not wanted:
            raise _Unwanted
        self.said = time.monotonic()

    async def _send(self, number: int, piece: bytes) -> Part:
        for wait in (1, 5, None):
            try:
                return await self.run.storage.send_part(self.key, self.handle, number, piece)
            except StorageError:
                if wait is None:
                    raise
                await asyncio.sleep(wait)
        raise AssertionError


async def _make(run: Runtime, org_id: UUID, export_id: UUID, key: str) -> int:
    storage: Storage = run.storage
    part = max(PART, await stored(run, org_id) * 11 // 10 // MOST_PARTS)
    handle = await storage.begin(key)
    out = _Sending(run, org_id, export_id, key, handle, part)
    try:
        await out.live()
        await _write(run, org_id, out)
        await out.pour(last=True)
        await out.live()
        await storage.finish(key, handle, out.parts)
    except BaseException:
        try:
            await storage.drop(key, handle)
        except StorageError as e:
            log.warning("the start of an export stays behind", extra={"error": str(e)})
        raise
    return out.held.size


@dataclass
class _Known:
    """Names to put next to ids in the CSV files."""

    people: dict[Any, str] = field(default_factory=dict)
    projects: dict[Any, str] = field(default_factory=dict)


async def _write(run: Runtime, org_id: UUID, out: _Sending) -> None:
    began = datetime.now(UTC)
    known = _Known()
    described: list[dict[str, Any]] = []
    missing: list[str] = []
    with zipfile.ZipFile(out.held, "w", zipfile.ZIP_DEFLATED) as z:  # type: ignore[call-overload]
        for taking in TAKINGS:
            for table in taking.tables:
                described.append(await _table(run, org_id, taking.module, table, known, z, out))
        async for path, version_id in _files(run, org_id, known):
            # Most files are compressed already
            info = zipfile.ZipInfo(path, date_time=began.timetuple()[:6])
            try:
                pieces = version_bytes(run, org_id, version_id)
                first = await anext(pieces, b"")
            except Missing:
                missing.append(path)
                continue
            with z.open(info, "w", force_zip64=True) as f:
                f.write(first)
                async for piece in pieces:
                    f.write(piece)
                    await out.pour()
        about = {
            "organization": await org_name(run, org_id),
            "started_at": began,
            "finished_at": datetime.now(UTC),
            "tables": described,
            "not_included": _left_out(),
            "missing_files": missing,
        }
        z.writestr("format.json", _json(about, indent=2))
        z.writestr("README.md", _readme(about))


async def _table(
    run: Runtime, org_id: UUID, module: Module, table: Table, known: _Known,
    z: zipfile.ZipFile, out: _Sending,
) -> dict[str, Any]:  # fmt: skip
    """As JSON, and beside it as CSV, both from one reading."""
    names = [c.name for c in table.columns]
    more = ["path"] if table.name == "file_versions" else []
    types: list[str] = []
    count = 0
    with SpooledTemporaryFile(IN_MEMORY) as sheet:
        with z.open(f"json/{table.name}.json", "w", force_zip64=True) as f:

            def add(rows: Sequence[Sequence[Any]], *, first: bool) -> None:
                kept = [dict(zip(names, r, strict=True)) for r in rows]
                _learn(table, kept, known)
                for row in kept if more else ():
                    row["path"] = _path(row, known) if row["state"] == "ready" else None
                f.write((b"" if first else b",\n") + b",\n".join(_json(r) for r in kept))
                sheet.write(sheets.rows(_cells(table, r, known) for r in kept).encode())

            f.write(b"[")
            sheet.write(sheets.rows([_heads(table, [*names, *more])]).encode())
            async for page in pages(run.db, org_id, module, table):
                types = page.types
                if page.rows:
                    # In a thread: a page can take a moment, and others are waiting
                    await asyncio.to_thread(add, page.rows, first=count == 0)
                    count += len(page.rows)
                    await out.pour()
            f.write(b"]\n")
        sheet.seek(0)
        with z.open(f"csv/{table.name}.csv", "w", force_zip64=True) as f:
            # Sent on piece by piece, so a long table never lies in memory whole
            while await asyncio.to_thread(_copy, sheet, f):
                await out.pour()
        await out.pour()
    return {
        "name": table.name, "about": table.about, "rows": count,
        "columns": [{"name": n, "type": t}
                    for n, t in zip([*names, *more], [*types, *(["text"] * len(more))],
                                    strict=True)],
    }  # fmt: skip


def _copy(sheet: IO[bytes], to: IO[bytes]) -> bool:
    """A few megabytes. False at the end."""
    piece = sheet.read(4 * 2**20)
    to.write(piece)
    return bool(piece)


def _learn(table: Table, rows: Sequence[Mapping[str, Any]], known: _Known) -> None:
    if table.name == "people":
        known.people |= {r["id"]: r["name"] for r in rows}
    elif table.name == "projects":
        known.projects |= {r["id"]: r["code"] for r in rows}


def _heads(table: Table, names: Sequence[str]) -> list[str]:
    """After each person and project, a column with the name."""
    out: list[str] = []
    for n in names:
        out.append(n)
        if n in table.people:
            out.append(n.removesuffix("_id") + "_name")
        elif n == "project_id":
            out.append("project_code")
    return out


def _cells(table: Table, row: Mapping[str, Any], known: _Known) -> list[object]:
    out: list[object] = []
    for n, value in row.items():
        out.append(plain(value) if n in table.rich else _cell(value))
        if n in table.people:
            out.append(known.people.get(value))
        elif n == "project_id":
            out.append(known.projects.get(value))
    return out


def _cell(value: Any) -> object:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, list) and not any(isinstance(v, dict | list) for v in value):
        return ", ".join(map(str, value))
    return _json(value).decode() if isinstance(value, dict | list) else value


def _json(value: Any, **how: Any) -> bytes:
    def say(x: Any) -> str:
        return x.isoformat() if hasattr(x, "isoformat") else str(x)

    return json.dumps(value, default=say, ensure_ascii=False, **how).encode()


async def _files(run: Runtime, org_id: UUID, known: _Known) -> AsyncIterator[tuple[str, UUID]]:
    table = next(t for t in FILE.tables if t.name == "file_versions")
    names = [c.name for c in table.columns]
    async for page in pages(run.db, org_id, FILE.module, table):
        for r in page.rows:
            row = dict(zip(names, r, strict=True))
            if row["state"] == "ready":
                yield _path(row, known), row["id"]


def _path(row: Mapping[str, Any], known: _Known) -> str:
    """A name that every system can write, and that no other file here has."""
    name = re.sub(r'[\x00-\x1f\x7f/\\:*?"<>|]', "_", row["name"]).strip(" .") or "file"
    stem, dot, kind = name.rpartition(".")
    if not stem or len(kind) > 10:
        stem, dot, kind = name, "", ""
    mark = str(row["file_id"])[-12:]
    folder = known.projects.get(row["project_id"], "other")
    return f"files/{folder}/{stem[:100].strip(' .')} ({mark} v{row['number']}){dot}{kind}"


def _left_out() -> dict[str, str]:
    return {f"{t.module.value}.{what}": why for t in TAKINGS for what, why in t.left_out.items()}


_WORDS = """# {organization}

Everything that {organization} keeps in Stratum, as it was between {started_at:%-d %B %Y %H:%M} and
{finished_at:%H:%M} UTC. Something changed in those minutes can be in one table and not yet in
another.

- `json/` has each table as a list of records, exactly as it is kept
- `csv/` has the same tables for a spreadsheet, with the names of people and projects added.
  Text that a spreadsheet would run as a formula has a `'` in front
- `files/` has every version of every file, in a folder for each project
- `format.json` describes all of this for programs

## Reading it

- `id` names a record. A column such as `task_id` holds the `id` of a record in another table
- Moments are in UTC and written as ISO 8601. Dates are plain dates
- Money is in the smallest unit of its currency: 1250 with EUR is 12.50 euro
- Durations are in seconds
- Formatted text is kept as a tree of nodes in JSON, and as plain text in CSV
"""


def _readme(about: Mapping[str, Any]) -> str:
    lines = [_WORDS.format(**about), "\n## Tables\n"]
    for t in about["tables"]:
        lines.append(f"\n### {t['name']}\n\n{t['about']}. Rows: {t['rows']}.\n\n")
        lines += [f"- `{c['name']}` {c['type']}\n" for c in t["columns"]]
    lines.append("\n## What is not in here\n\n")
    reasons: dict[str, list[str]] = {}
    for what, why in about["not_included"].items():
        reasons.setdefault(why, []).append(f"`{what}`")
    lines += [f"- {', '.join(names)}: {why}\n" for why, names in reasons.items()]
    if about["missing_files"]:
        lines.append("\n## Files that could not be found\n\n")
        lines += [f"- {path}\n" for path in about["missing_files"]]
    return "".join(lines)
