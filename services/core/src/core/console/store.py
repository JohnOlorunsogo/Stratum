"""What the console keeps, read and written with a database role that only it has."""

import json
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Annotated, Any, cast
from uuid import UUID, uuid7

from fastapi import Depends, Request
from sqlalchemy import Row, text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from core.kit.caller import current_caller
from core.kit.config import settings
from core.kit.db import engine


@dataclass
class Do:
    """Inside one transaction."""

    conn: AsyncConnection

    async def run(self, sql: str, **values: Any) -> int:
        return (await self.conn.execute(text(sql), values)).rowcount

    async def one(self, sql: str, **values: Any) -> Row[Any] | None:
        return (await self.conn.execute(text(sql), values)).first()

    async def all(self, sql: str, **values: Any) -> Sequence[Row[Any]]:
        return (await self.conn.execute(text(sql), values)).all()

    async def write_down(
        self, staff_id: UUID | None, action: str, *, org: UUID | None = None,
        reason: str | None = None, **detail: Any,
    ) -> None:  # fmt: skip
        """The operators' own log, which nobody can change."""
        await self.run(
            "INSERT INTO operator.action (id, staff_id, action, about_org, reason, detail, ip)"
            " VALUES (:id, :staff, :action, :org, :reason, CAST(:detail AS jsonb), :ip)",
            id=uuid7(), staff=staff_id, action=action, org=org, reason=reason,
            detail=json.dumps(detail, default=str), ip=current_caller.get().ip,
        )  # fmt: skip


class Store:
    def __init__(self) -> None:
        self.engine: AsyncEngine = engine(settings().operator_database_url, pool_size=3)

    @asynccontextmanager
    async def begin(self) -> AsyncIterator[Do]:
        async with self.engine.begin() as conn:
            yield Do(conn)

    async def close(self) -> None:
        await self.engine.dispose()


def _store(request: Request) -> Store:
    return cast(Store, request.app.state.store)


Kept = Annotated[Store, Depends(_store)]
