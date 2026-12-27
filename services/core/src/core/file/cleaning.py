"""Erases from the storage what is no longer anyone's, and forgets uploads nobody finished."""

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from core.file import uploads
from core.kit.db import Module
from core.kit.logs import log
from core.kit.runtime import Runtime
from core.kit.storage import StorageError


async def erase(engine: AsyncEngine, run: Runtime) -> int:
    """A job. Returns how many it erased."""
    async with engine.connect() as conn:
        rows = (
            await conn.execute(
                text("SELECT org_id, key, handle FROM file.doomed ORDER BY since LIMIT 200")
            )
        ).all()
    done = 0
    for r in rows:
        try:
            if r.handle:
                await run.storage.drop(r.key, r.handle)
            # Its parts can have been joined just before it was given up
            await run.storage.drop(r.key)
        except StorageError as e:
            log.warning("a file could not be erased yet", extra={"error": str(e)})
            continue
        async with engine.begin() as conn:
            await conn.execute(
                text("DELETE FROM file.doomed WHERE org_id = :org AND key = :key"),
                {"org": r.org_id, "key": r.key},
            )
        done += 1
    return done


async def forget_uploads(engine: AsyncEngine, run: Runtime) -> int:
    """A job."""
    async with engine.connect() as conn:
        rows = (
            await conn.execute(
                text("SELECT org_id, id FROM file.upload WHERE expires_at < now() LIMIT 500")
            )
        ).all()
    for r in rows:
        async with run.db.transaction(Module.FILE, org_id=r.org_id) as tx:
            await uploads.abandon(tx, r.id)
    return len(rows)
