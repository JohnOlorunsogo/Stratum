"""Whether each part of Background works, written down where operators can see it."""

import time

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from core.kit.logs import log

# Most steps run many times a second. Once in this many seconds is enough to know
_EVERY = 60.0


class Pulse:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine
        self._said: dict[str, float] = {}
        self._failing: set[str] = set()

    async def begin(self) -> None:
        """Forgets steps that no longer exist, which would seem silent forever."""
        async with self._engine.begin() as conn:
            await conn.execute(text("DELETE FROM events.job"))

    async def ran(self, name: str, idle: float) -> None:
        now = time.monotonic()
        if name not in self._failing and now - self._said.get(name, -_EVERY) < _EVERY:
            return
        if await self._write(name, idle, "ran_at = now(), failed_at = NULL, error = NULL", None):
            self._said[name] = now
            self._failing.discard(name)

    async def failed(self, name: str, idle: float, e: Exception) -> None:
        self._failing.add(name)
        # Its kind, not its words: those can hold what someone wrote
        await self._write(
            name, idle, "failed_at = coalesce(job.failed_at, now()), error = excluded.error",
            type(e).__name__,
        )  # fmt: skip

    async def _write(self, name: str, idle: float, change: str, error: str | None) -> bool:
        try:
            async with self._engine.begin() as conn:
                await conn.execute(
                    text(
                        "INSERT INTO events.job (name, idle_secs, ran_at, failed_at, error)"  # noqa: S608
                        " VALUES (:name, :idle, CASE WHEN CAST(:error AS text) IS NULL THEN now()"
                        "   END, CASE WHEN CAST(:error AS text) IS NOT NULL THEN now() END, :error)"
                        " ON CONFLICT (name) DO UPDATE"
                        f" SET idle_secs = excluded.idle_secs, {change}"
                    ),
                    {"name": name, "idle": idle, "error": error},
                )
            return True
        except Exception:
            log.warning("could not write down how a step is", extra={"step": name}, exc_info=True)
            return False
