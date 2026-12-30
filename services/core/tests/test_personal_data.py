"""The list of personal data says what the database holds: no more and no less."""

import re
from collections import defaultdict
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

LIST = Path(__file__).parents[1] / "PERSONAL_DATA.md"
# Names that a field about a person has
ABOUT_PEOPLE = re.compile(
    r"_by$|^user_id$|^actor_|^author_id$|^owner_id$|^lead_id$|^principal_id$|email$|^phone$|^ip$"
    r"|_ip$|^device$|^recipient$|^note$|^body$|_as$|_name$"
)


async def test_every_field_about_people_is_listed(relay_engine: AsyncEngine) -> None:
    rows = re.findall(r"^\| (\w+\.\w+) \| ([^|]+) \|", LIST.read_text(), re.M)
    listed = {table: set(fields.split(", ")) for table, fields in rows}
    assert len(rows) == len(listed), "a table is there twice"
    real: defaultdict[str, set[str]] = defaultdict(set)
    async with relay_engine.connect() as conn:
        for schema, table, column in await conn.execute(
            text(
                "SELECT n.nspname, c.relname, a.attname FROM pg_attribute a"
                " JOIN pg_class c ON c.oid = a.attrelid"
                " JOIN pg_namespace n ON n.oid = c.relnamespace"
                " WHERE n.nspname IN ('identity', 'work', 'time_budget', 'collaboration', 'file',"
                "  'notification', 'platform', 'ai', 'events', 'kit', 'operator')"
                " AND c.relkind IN ('r', 'p')"
                " AND NOT c.relispartition AND a.attnum > 0 AND NOT a.attisdropped"
            )
        ):
            real[f"{schema}.{table}"].add(column)
    gone = {f"{t}.{c}" for t, columns in listed.items() for c in columns - real[t]}
    assert not gone, "these no longer exist"
    missing = {
        f"{t}.{c}"
        for t, columns in real.items()
        for c in columns - listed.get(t, set())
        if ABOUT_PEOPLE.search(c)
    }
    assert not missing, "these are about people: say why they are kept, and until when"
