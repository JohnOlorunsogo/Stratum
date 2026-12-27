"""What a module gives to an export of everything an organization has.

Each module lists its own tables here, or says why one stays out. A test compares that with the
database, so a new table or column cannot be forgotten.
"""

from collections.abc import AsyncIterator, Mapping, Sequence
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from psycopg import postgres
from sqlalchemy import text

from core.kit.db import Database, Module

PAGE = 1000
# How we keep things, and nothing that someone put in
PLUMBING = frozenset({"org_id", "cell", "version", "words"})


@dataclass(frozen=True)
class Column:
    name: str
    sql: str


@dataclass(frozen=True)
class Table:
    name: str
    about: str
    # The table is `t`. More can be joined to it
    source: str
    # `name`, or `name=sql`
    given: tuple[str, ...]
    # Unique within an organization, in the order of an index
    key: tuple[str, ...] = ("id",)
    where: str = "true"
    # Columns that hold a person, and those that hold formatted text
    people: tuple[str, ...] = ()
    rich: tuple[str, ...] = ()
    org: str = "t.org_id"

    @property
    def columns(self) -> list[Column]:
        split = (c.partition("=") for c in self.given)
        return [Column(name, sql or f"t.{name}") for name, _, sql in split]


@dataclass(frozen=True)
class Taking:
    """One module's part."""

    module: Module
    tables: tuple[Table, ...]
    # `table`, or `table.column`, and why
    left_out: Mapping[str, str]


@dataclass(frozen=True)
class Rows:
    types: list[str]
    rows: Sequence[Sequence[Any]]


async def pages(db: Database, org_id: UUID, module: Module, table: Table) -> AsyncIterator[Rows]:
    """At least one page, which can be empty. Each is read by itself, because all of it can take
    longer than a transaction should last."""
    columns = table.columns
    last: Sequence[Any] | None = None
    order = ", ".join(f"t.{k}" for k in table.key)
    marks = ", ".join(f":k{i}" for i in range(len(table.key)))
    names = ", ".join(c.sql for c in columns)
    while True:
        after = f" AND ({order}) > ({marks})" if last else ""
        async with db.transaction(module, org_id=org_id) as tx:
            found = await tx.conn.execute(
                text(
                    f"SELECT {names}, {order} FROM {table.source}"  # noqa: S608
                    f" WHERE {table.org} = :org AND {table.where}{after} ORDER BY {order} LIMIT :n"
                ),
                {"org": org_id, "n": PAGE, **{f"k{i}": v for i, v in enumerate(last or ())}},
            )
            about = found.cursor.description
            types = [_type(d[1]) for d in about[: len(columns)]]
            rows = [tuple(r) for r in found.all()]
        yield Rows(types, [r[: len(columns)] for r in rows])
        if len(rows) < PAGE:
            return
        last = rows[-1][len(columns) :]


def _type(oid: Any) -> str:
    info = postgres.types.get(oid)
    if info is None:
        return "text"
    return f"{info.name}[]" if info.array_oid == oid else info.name
