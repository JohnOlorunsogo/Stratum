"""Pictures of what is in a file, so nobody has to open an unknown document to see it."""

import asyncio
import io
import json
import sys
from uuid import UUID

import httpx
from sqlalchemy.ext.asyncio import AsyncEngine

from core.file import files
from core.file.files import PageSize, key_of
from core.file.kinds import drawn_as, ending
from core.file.scan import at_work, put_off, take
from core.kit.config import settings
from core.kit.db import Module
from core.kit.logs import log
from core.kit.runtime import Runtime

_SECONDS = 90
# After that it goes without. The file itself can be opened all along
_TRIES = 3


class Undrawable(Exception):
    pass


async def draw(how: str, raw: bytes) -> list[tuple[bytes, PageSize]]:
    process = await asyncio.create_subprocess_exec(
        sys.executable, "-I", "-m", "core.file.draw", how,
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL, env={},
    )  # fmt: skip
    try:
        async with asyncio.timeout(_SECONDS):
            out, _ = await process.communicate(raw)
    except TimeoutError as e:
        raise Undrawable("it took too long") from e
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()
    if process.returncode:
        raise Undrawable(f"the drawing ended with {process.returncode}")
    first, _, rest = out.partition(b"\n")
    pages, at = [], 0
    for size in json.loads(first):
        pages.append(
            (rest[at : at + size["bytes"]], PageSize(width=size["width"], height=size["height"]))
        )
        at += size["bytes"]
    if not pages:
        raise Undrawable("it has no pages")
    return pages


async def _as_pdf(name: str, raw: bytes) -> bytes:
    """By LibreOffice, in a container that reaches nothing."""
    async with httpx.AsyncClient(timeout=_SECONDS) as http:
        answer = await http.post(
            f"{settings().office_url}/forms/libreoffice/convert",
            # Its name says nothing there but the ending, which tells what to read it as
            files={"files": (f"document.{ending(name)}", io.BytesIO(raw))},
            data={"nativePages": "1-20"},
        )
    if answer.status_code in (400, 409, 422):
        raise Undrawable(f"the converter refused it: {answer.status_code} {answer.text[:200]}")
    answer.raise_for_status()
    return answer.content


async def draw_next(engine: AsyncEngine, run: Runtime) -> int:
    """A job. Draws one version, and says whether there was one."""
    taken = await take(engine, "preview = 'waiting'")
    if taken is None:
        return 0
    org_id, version_id, tries = taken
    try:
        async with at_work(engine, org_id, version_id):
            await _draw(run, org_id, version_id)
    except Exception as e:
        log.info(
            "a preview could not be made",
            extra={"version": str(version_id), "try": tries, "error": f"{type(e).__name__}: {e}"},
        )
        if isinstance(e, Undrawable) or tries >= _TRIES:
            async with run.db.transaction(Module.FILE, org_id=org_id) as tx:
                await files.drawn(tx, version_id, None)
        else:
            await put_off(engine, org_id, version_id, 20.0 * tries)
    return 1


async def _draw(run: Runtime, org_id: UUID, version_id: UUID) -> None:
    async with run.db.transaction(Module.FILE, org_id=org_id) as tx:
        v = await tx.one(
            "SELECT name, size, kind FROM file.version"
            " WHERE org_id = :org AND id = :id AND preview = 'waiting'",
            org=org_id, id=version_id,
        )  # fmt: skip
    how = drawn_as(v.kind, v.size) if v else None
    if v is None or how is None:
        return
    raw = b"".join([p async for p in run.storage.read(key_of(org_id, version_id))])
    if how == "office":
        raw = await _as_pdf(v.name, raw)
    pages = await draw("picture" if how == "picture" else "pdf", raw)
    keys = [key_of(org_id, version_id, i) for i in range(len(pages))]
    for key, (picture, _) in zip(keys, pages, strict=True):
        await run.storage.put(key, picture, "image/webp")
    async with run.db.transaction(Module.FILE, org_id=org_id) as tx:
        if not await files.drawn(tx, version_id, [size for _, size in pages]):
            # Deleted while it was drawn
            await files.doom(tx, keys)
