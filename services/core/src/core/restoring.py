"""Puts the work of one organization back to how it was, from a copy of the database as it was then.
infra/hosted/restore-organization.sh makes that copy and runs this:

    python -m core.restoring ORG MOMENT        with RESTORE_FROM and RESTORE_TO in the environment

What goes back: projects, tasks, time, money, comments and files. What stays as it is now: who
belongs to the organization, how they sign in, its plan and its audit log. So nobody who was
removed since gets in again. Nothing of another organization is read or written.

Background must be stopped, or it could write in between. The script sees to that.
"""

import asyncio
import os
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Any, LiteralString, cast
from uuid import UUID

import psycopg
from psycopg import sql
from psycopg.rows import namedtuple_row

from core.file.files import key_of
from core.identity import operator_view
from core.kit import audit
from core.kit.db import Module
from core.kit.errors import Problem
from core.kit.logs import log
from core.kit.runtime import Runtime
from core.work.grants import write as write_grants

type Conn = psycopg.AsyncConnection[Any]

SCHEMAS = ("work", "time_budget", "collaboration", "file")
# About the storage and the clock on the wall, so only true now
KEPT = {"file.doomed", "file.upload", "time_budget.running_timer"}
# Longer than any request may take, so that none that began before is still writing
SETTLE = 10


class Table:
    def __init__(self, schema: str, name: str, columns: list[str]) -> None:
        self.title, self.at = f"{schema}.{name}", sql.Identifier(schema, name)
        self.columns = sql.SQL(", ").join(map(sql.Identifier, columns))


async def _tables(conn: Conn) -> list[Table]:
    """From the catalog, so none is forgotten. Without columns that the database works out."""
    rows = await conn.execute(
        "SELECT n.nspname, c.relname, array_agg(a.attname::text ORDER BY a.attname) AS columns"
        " FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace"
        " JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum > 0 AND NOT a.attisdropped"
        "   AND a.attgenerated = ''"
        " WHERE n.nspname = ANY(%s) AND c.relkind IN ('r', 'p') AND NOT c.relispartition"
        " GROUP BY 1, 2 HAVING bool_or(a.attname = 'org_id') ORDER BY 1, 2",
        [list(SCHEMAS)],
    )
    return [Table(r.nspname, r.relname, r.columns) for r in await rows.fetchall()]


async def _same_shape(before: Conn, now: Conn) -> list[Table]:
    ours, theirs = await _tables(now), await _tables(before)
    shape = [[(t.title, t.columns.as_string(None)) for t in x] for x in (ours, theirs)]
    if shape[0] != shape[1]:
        raise SystemExit("The copy has other tables than the database now. Migrate the copy first")
    return [t for t in ours if t.title not in KEPT]


async def _replace(before: Conn, now: Conn, org: UUID, tables: list[Table]) -> dict[str, int]:
    of_org = sql.SQL(" WHERE org_id = {}").format(sql.Literal(org))
    for t in tables:
        await now.execute(sql.SQL("DELETE FROM {}").format(t.at) + of_org)
    counts = {}
    for t in tables:
        out = sql.SQL("COPY (SELECT {} FROM {}{}) TO STDOUT (FORMAT binary)").format(
            t.columns, t.at, of_org
        )
        into = sql.SQL("COPY {} ({}) FROM STDIN (FORMAT binary)").format(t.at, t.columns)
        async with before.cursor() as reading, now.cursor() as writing:
            async with reading.copy(out) as source, writing.copy(into) as target:
                async for block in source:
                    await target.write(block)
            counts[t.title] = writing.rowcount
    return counts


async def _nothing_dangles(now: Conn, org: UUID, tables: list[Table]) -> None:
    """The database does not check while it is told to copy, so this does."""
    ours = {t.title for t in tables}
    rows = await now.execute(
        "SELECT n.nspname || '.' || c.relname AS title, n.nspname, c.relname, k.conname,"
        "  m.nspname AS to_schema, d.relname AS to_name,"
        "  ARRAY(SELECT attname::text FROM unnest(k.conkey) WITH ORDINALITY x(n, i)"
        "    JOIN pg_attribute ON attrelid = c.oid AND attnum = x.n ORDER BY i) AS here,"
        "  ARRAY(SELECT attname::text FROM unnest(k.confkey) WITH ORDINALITY x(n, i)"
        "    JOIN pg_attribute ON attrelid = d.oid AND attnum = x.n ORDER BY i) AS there"
        " FROM pg_constraint k JOIN pg_class c ON c.oid = k.conrelid"
        " JOIN pg_namespace n ON n.oid = c.relnamespace JOIN pg_class d ON d.oid = k.confrelid"
        " JOIN pg_namespace m ON m.oid = d.relnamespace"
        " WHERE k.contype = 'f' AND k.conparentid = 0 AND n.nspname = ANY(%s)",
        [list(SCHEMAS)],
    )
    for k in await rows.fetchall():
        fits = sql.SQL(" AND ").join(
            sql.SQL("d.{} = c.{}").format(sql.Identifier(there), sql.Identifier(here))
            for here, there in zip(k.here, k.there, strict=True)
        )
        whole = sql.SQL(" AND ").join(
            sql.SQL("c.{} IS NOT NULL").format(sql.Identifier(here)) for here in k.here
        )
        table = sql.Identifier(k.nspname, k.relname)
        lost = sql.SQL(
            " WHERE c.org_id = {} AND {} AND NOT EXISTS (SELECT FROM {} d WHERE {})"
        ).format(sql.Literal(org), whole, sql.Identifier(k.to_schema, k.to_name), fits)
        if k.title not in ours:
            # What stayed, about something that did not exist then
            await now.execute(sql.SQL("DELETE FROM {} c").format(table) + lost)
            continue
        found = await now.execute(sql.SQL("SELECT count(*) AS n FROM {} c").format(table) + lost)
        if n := (await found.fetchone()).n:  # type: ignore[union-attr]
            raise SystemExit(f"{n} rows of {k.title} point at nothing ({k.conname})")


async def _ids(conn: Conn, query: LiteralString, org: UUID) -> set[Any]:
    return {r[0] for r in await (await conn.execute(query, [org])).fetchall()}


PROJECTS: LiteralString = "SELECT id FROM work.project WHERE org_id = %s"
TEAMS: LiteralString = "SELECT id FROM identity.team WHERE org_id = %s"


async def _keys(conn: Conn, org: UUID) -> set[str]:
    """What the storage holds of the files that the database knows."""
    rows = await conn.execute(
        "SELECT id, jsonb_array_length(pages) AS pages FROM file.version WHERE org_id = %s", [org]
    )
    return {key_of(org, r.id, p) for r in await rows.fetchall() for p in (None, *range(r.pages))}


async def _files(now: Conn, org: UUID, before: set[str]) -> set[str]:
    """The storage must not erase what is back, and has no use for what is gone."""
    after = await _keys(now, org)
    await now.execute(
        "DELETE FROM file.doomed WHERE org_id = %s AND key = ANY(%s)", [org, list(after)]
    )
    await now.execute(
        "INSERT INTO file.doomed (org_id, key) SELECT %s, unnest(%s::text[])"
        " ON CONFLICT DO NOTHING",
        [org, list(before - after)],
    )
    return after


@asynccontextmanager
async def _connect(url: str) -> AsyncIterator[Conn]:
    conn = await psycopg.AsyncConnection.connect(url, row_factory=namedtuple_row)
    async with conn:
        yield cast(Conn, conn)


async def restore(
    run: Runtime, org: UUID, at: datetime, copy: str, live: str, *, settle: float = SETTLE
) -> tuple[dict[str, int], set[str]]:
    """How many rows there are of each kind, and what the storage must have.

    `copy` and `live` are the addresses of both databases, for a role that may do anything."""
    async with _connect(copy) as before, _connect(live) as now:
        await before.execute("SET default_transaction_read_only = on")
        await before.commit()
        status = await (
            await now.execute("SELECT status FROM identity.organization WHERE id = %s", [org])
        ).fetchone()
        if status is None or status[0] not in ("active", "suspended"):
            raise SystemExit("There is no such organization that is open or suspended")
        await now.commit()
        if status[0] == "active":
            await operator_view.suspend(
                run.db, org, f"We are restoring your organization's work to {at:%d %B %Y, %H:%M}"
                " UTC. Nobody can use it meanwhile. It opens again when we are done",
            )  # fmt: skip
        await asyncio.sleep(settle)

        tables = await _same_shape(before, now)
        projects, keys = await _ids(now, PROJECTS, org), await _keys(now, org)
        teams = await _ids(before, TEAMS, org) - await _ids(now, TEAMS, org)
        await now.commit()
        async with now.transaction():
            await now.execute("SET LOCAL session_replication_role = replica")
            counts = await _replace(before, now, org, tables)
            await _nothing_dangles(now, org, tables)
            files = await _files(now, org, keys)
        projects |= await _ids(now, PROJECTS, org)
        await now.commit()

    # Whoever left since has their part in the work again. This ends it, as it did then
    await operator_view.tell_who_left(run.db, org, since=at, teams=teams)
    for project_id in sorted(projects):
        async with run.db.transaction(Module.WORK, org_id=org) as tx:
            await write_grants(tx, run.authz, project_id)
    async with run.db.transaction(Module.PLATFORM, org_id=org) as tx:
        await audit.record(
            tx, "organization.restored", target=org, kind="organization", by="support",
            moment=f"{at:%Y-%m-%d %H:%M} UTC",
        )  # fmt: skip
    if status[0] == "active":
        await operator_view.reopen(run.db, org)
    rows = sum(counts.values())
    log.info("organization restored", extra={"organization": str(org), "rows": rows})
    return counts, files


async def main(argv: list[str]) -> None:
    if len(argv) != 2:
        raise SystemExit(__doc__)
    at = datetime.fromisoformat(argv[1])
    if at.tzinfo is None:
        raise SystemExit("Say the time zone too, such as 2027-01-31T14:00:00+00:00")
    run = await Runtime.start()
    try:
        counts, files = await restore(
            run, UUID(argv[0]), at, os.environ["RESTORE_FROM"], os.environ["RESTORE_TO"]
        )
    except Problem as e:
        raise SystemExit(e.title) from e
    finally:
        await run.close()
    for table, n in counts.items():
        if n:
            print(f"{n:>8}  {table}", file=sys.stderr)
    # For the script, which brings back those that the storage erased since
    print("\n".join(sorted(files)))


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1:]))
