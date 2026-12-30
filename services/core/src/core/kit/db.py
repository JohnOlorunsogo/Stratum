"""The only way to the database.

Each transaction takes one module's role and one organization. The role stops a module reading
another's tables; the organization feeds row security. Both use SET LOCAL semantics, so a pooled
connection cannot carry them into the next request.
"""

from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any
from uuid import UUID

from sqlalchemy import Row, text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, create_async_engine

from core.kit.logs import log


class Module(StrEnum):
    IDENTITY = "identity"
    WORK = "work"
    TIME_BUDGET = "time_budget"
    COLLABORATION = "collaboration"
    FILE = "file"
    NOTIFICATION = "notification"
    PLATFORM = "platform"
    AI = "ai"


@dataclass
class Tx:
    conn: AsyncConnection
    module: Module
    org_id: UUID | None
    user_id: UUID | None
    db: Database
    _after: list[Callable[[], Awaitable[None]]] = field(default_factory=list)

    def after_commit(self, action: Callable[[], Awaitable[None]]) -> None:
        """Run once the change is safe. Best effort: an event reader must reach the same result."""
        self._after.append(action)

    # Short forms, so the SQL stands out
    async def run(self, sql: str, **values: Any) -> int:
        """Returns how many rows changed."""
        return (await self.conn.execute(text(sql), values)).rowcount

    async def one(self, sql: str, **values: Any) -> Row[Any] | None:
        return (await self.conn.execute(text(sql), values)).one_or_none()

    async def all(self, sql: str, **values: Any) -> Sequence[Row[Any]]:
        return (await self.conn.execute(text(sql), values)).all()

    async def value(self, sql: str, **values: Any) -> Any:
        return await self.conn.scalar(text(sql), values)

    @asynccontextmanager
    async def within(self, org_id: UUID | None) -> AsyncIterator[None]:
        """Act inside an organization for a moment, for a change that touches several."""
        before = self.org_id
        await self._set_org(org_id)
        yield
        await self._set_org(before)

    async def _set_org(self, org_id: UUID | None) -> None:
        self.org_id = org_id
        await self.run("SELECT set_config('app.org_id', :org, true)", org=str(org_id or ""))


def engine(url: str, *, pool_size: int = 10) -> AsyncEngine:
    return create_async_engine(
        url,
        pool_size=pool_size,
        max_overflow=pool_size,
        pool_timeout=5,
        # No ping before each use: the first failure after a failover empties the whole pool
        pool_recycle=300,
        # An error must not carry emails or hashes into the logs
        hide_parameters=True,
        connect_args={
            "connect_timeout": 5,
            "options": "-c statement_timeout=5000 -c lock_timeout=3000"
            " -c idle_in_transaction_session_timeout=15000",
        },
    )


class Database:
    def __init__(self, url: str) -> None:
        self.engine = engine(url)

    @asynccontextmanager
    async def transaction(
        self, module: Module, *, org_id: UUID | None, user_id: UUID | None = None
    ) -> AsyncIterator[Tx]:
        async with self.engine.begin() as conn:
            # The same as three SET LOCAL statements, in one round trip
            await conn.execute(
                text(
                    "SELECT set_config('role', :role, true),"
                    " set_config('app.org_id', :org, true),"
                    " set_config('app.user_id', :user, true)"
                ),
                {
                    "role": f"module_{module.value}",
                    "org": str(org_id or ""),
                    "user": str(user_id or ""),
                },
            )
            tx = Tx(conn, module, org_id, user_id, self)
            yield tx
        for action in tx._after:
            try:
                await action()
            except Exception:
                log.warning("after-commit action failed; its reader will catch up", exc_info=True)

    async def close(self) -> None:
        await self.engine.dispose()
