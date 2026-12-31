"""The text of a version, read when something first asks for it, and kept as long as the version.

Background reads it, like it draws previews: only from there the converter can be reached, and
whoever asked must not open what strangers sent."""

from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncEngine

from core.file import scan
from core.file.base import org_of
from core.file.files import key_of
from core.file.kinds import read_as
from core.file.office import Refused, as_pdf
from core.kit.db import Module, Tx
from core.kit.logs import log
from core.kit.reading import MOST_PAGES, Found, read
from core.kit.runtime import Runtime

_SECONDS = 90
_TRIES = 3
_TABLE = "file.reading"


class FileText(BaseModel):
    """`no_text`: a scan, or empty. `not_text`: a picture, an archive or the like. `trouble`: it
    could not be tried, and can be asked for again in some minutes."""

    state: Literal[
        "waiting", "read", "no_text", "not_text", "too_large", "locked", "broken", "trouble"
    ]
    # In order. One without text is empty, such as a scanned page between others
    pages: list[str] = []
    # It goes on after these
    more: bool = False


async def of(tx: Tx, version: Any) -> FileText:
    """Of one that passed the virus check."""
    how = read_as(version.name, version.kind, version.size)
    if how in ("not_text", "too_large"):
        return FileText(state=how)
    await tx.run(
        "INSERT INTO file.reading (org_id, id) VALUES (:org, :id)"
        " ON CONFLICT (org_id, id) DO UPDATE SET state = 'waiting', next_try = now(), tries = 0,"
        "   ended_at = NULL"
        " WHERE reading.state = 'trouble' AND reading.ended_at < now() - interval '10 minutes'",
        org=org_of(tx), id=version.id,
    )  # fmt: skip
    row = await tx.one(
        "SELECT state, pages, more FROM file.reading WHERE org_id = :org AND id = :id",
        org=org_of(tx), id=version.id,
    )  # fmt: skip
    return FileText.model_validate(row, from_attributes=True)


async def read_next(engine: AsyncEngine, run: Runtime) -> int:
    """A job. Reads one version, and says whether there was one."""
    taken = await scan.take(engine, "state = 'waiting'", of=_TABLE)
    if taken is None:
        return 0
    org_id, version_id, tries = taken
    found: Found | FileText | None
    try:
        async with scan.at_work(engine, org_id, version_id, of=_TABLE):
            found = await _read(run, org_id, version_id)
    except Exception as e:
        # Never what is in the document
        log.info(
            "a text could not be read yet",
            extra={"version": str(version_id), "try": tries, "error": type(e).__name__},
        )
        if tries < _TRIES:
            await scan.put_off(engine, org_id, version_id, 10.0 * tries, of=_TABLE)
            return 1
        found = FileText(state="trouble")
    if found:
        async with run.db.transaction(Module.FILE, org_id=org_id) as tx:
            # If the version is gone, so is this row
            await tx.run(
                "UPDATE file.reading SET state = :state, pages = :pages, more = :more,"
                " ended_at = now() WHERE org_id = :org AND id = :id AND state = 'waiting'",
                org=org_id, id=version_id, **found.model_dump(),
            )  # fmt: skip
    return 1


async def _read(run: Runtime, org_id: UUID, version_id: UUID) -> Found | None:
    async with run.db.transaction(Module.FILE, org_id=org_id) as tx:
        v = await tx.one(
            "SELECT name, size, kind, checked FROM file.version"
            " WHERE org_id = :org AND id = :id AND state = 'ready'",
            org=org_id, id=version_id,
        )  # fmt: skip
    if v is None:
        return None
    how = read_as(v.name, v.kind, v.size)
    if how == "not_text":
        # Renamed since it was asked for
        return Found(state=how)
    raw = b"".join([p async for p in run.storage.read(key_of(org_id, version_id))])
    if how == "office":
        try:
            # One more than we take, to know whether it goes on
            raw = await as_pdf(v.name, raw, pages=MOST_PAGES + 1, seconds=_SECONDS)
        except Refused as e:
            # Of the oldest formats only the virus check says that they are locked
            return Found(state="locked" if e.locked or v.checked == "locked" else "broken")
    return await read("text" if how == "text" else "pdf", raw, seconds=_SECONDS)
