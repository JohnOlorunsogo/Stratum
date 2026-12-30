"""Deletes every row of an organization that is closed for good.

A role of its own does it, and the database lets that role delete only what belongs to an
organization whose time has run out. The tables come from the catalog, so none is forgotten.
"""

from collections.abc import Awaitable, Callable
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

# The organization itself goes last. Until then all of this can be done again
_SCHEMAS = (
    "ai", "notification", "collaboration", "time_budget", "file", "work", "platform", "events",
    "identity",
)  # fmt: skip
AUDIT = frozenset({"platform.audit_event", "platform.audit_head"})


async def _delete(engine: AsyncEngine, org_id: UUID, tables: dict[str, str]) -> dict[str, int]:
    """In one statement, so that it does not matter which of them points at which."""
    if not tables:
        return {}
    # The names are from the catalog, not from anyone's request
    parts, counts = [], []
    for n, (table, column) in enumerate(sorted(tables.items())):
        parts.append(f"d{n} AS (DELETE FROM {table} WHERE {column} = :org RETURNING 1)")  # noqa: S608
        counts.append(f'(SELECT count(*) FROM d{n}) AS "{table}"')  # noqa: S608
    async with engine.begin() as conn:
        await conn.execute(
            text(
                "SELECT set_config('role', 'core_eraser', true),"
                " set_config('app.org_id', :org, true),"
                # A large one takes its time, and nobody waits for it
                " set_config('statement_timeout', '900000', true)"
            ),
            {"org": str(org_id)},
        )
        row = (
            await conn.execute(
                text(f"WITH {', '.join(parts)} SELECT {', '.join(counts)}"), {"org": org_id}
            )
        ).one()
    return {k: v for k, v in row._mapping.items() if v}


async def _tables(engine: AsyncEngine, schema: str) -> dict[str, str]:
    async with engine.connect() as conn:
        rows = await conn.execute(
            text(
                "SELECT n.nspname || '.' || c.relname AS name FROM pg_class c"
                " JOIN pg_namespace n ON n.oid = c.relnamespace AND n.nspname = :schema"
                " JOIN pg_attribute a ON a.attrelid = c.oid AND a.attname = 'org_id'"
                "  AND NOT a.attisdropped"
                " WHERE c.relkind IN ('r', 'p') AND NOT c.relispartition"
            ),
            {"schema": schema},
        )
        found = {r.name: "org_id" for r in rows if r.name not in AUDIT}
    return found | ({"identity.organization": "id"} if schema == "identity" else {})


async def erase_rows(
    engine: AsyncEngine,
    org_id: UUID,
    before_last: Callable[[dict[str, int]], Awaitable[None]] | None = None,
) -> dict[str, int]:
    """How many there were in each table. `before_last` is for what needs to know who its people
    were, once all else is gone. It hears what went so far."""
    done: dict[str, int] = {}
    for schema in _SCHEMAS[:-1] * 2 + _SCHEMAS[-1:]:
        # Twice, for what a job wrote that had begun just before
        if schema == "identity":
            await _let_go(engine, org_id)
            if before_last:
                await before_last(done)
        for table, n in (await _delete(engine, org_id, await _tables(engine, schema))).items():
            done[table] = done.get(table, 0) + n
    return done


async def _let_go(engine: AsyncEngine, org_id: UUID) -> None:
    """Events that a reader failed at are tried again for ever, and could write something new."""
    async with engine.begin() as conn:
        await conn.execute(
            text(
                "DELETE FROM events.held WHERE envelope->>'orgid' = CAST(:org AS text)"
                " AND EXISTS (SELECT FROM identity.organization WHERE id = CAST(:org AS uuid)"
                "  AND status = 'closed' AND closes_at <= now())"
            ),
            {"org": str(org_id)},
        )


async def erase_audit(engine: AsyncEngine, org_id: UUID) -> None:
    await _delete(engine, org_id, dict.fromkeys(AUDIT, "org_id"))
