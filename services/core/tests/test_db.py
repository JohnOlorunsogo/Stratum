from uuid import uuid7

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, ProgrammingError

from core.kit.db import Database, Module


async def test_without_an_organization_the_query_fails(db: Database) -> None:
    with pytest.raises(DBAPIError, match="invalid input syntax for type uuid"):
        async with db.transaction(Module.WORK, org_id=None) as tx:
            await tx.conn.execute(text("SELECT * FROM events.key_head"))


async def test_the_login_role_can_do_nothing_without_a_module(db: Database) -> None:
    async with db.engine.connect() as conn:
        with pytest.raises(ProgrammingError, match="permission denied"):
            await conn.execute(text("SELECT * FROM events.key_head"))


@pytest.mark.parametrize("module", Module)
async def test_every_module_can_take_its_role_and_do_what_all_may(
    db: Database, module: Module
) -> None:
    """A role that came later must be made on servers that exist already: see 02-roles.sql."""
    org, person = uuid7(), uuid7()
    async with db.transaction(module, org_id=org, user_id=person) as tx:
        assert await tx.value("SELECT current_user") == f"module_{module}"
        assert await tx.value("SELECT count(*) FROM events.key_head") == 0
        await tx.run(
            "INSERT INTO kit.idempotency (user_id, key, request_hash) VALUES (:who, 'k', 'h')",
            who=person,
        )
        await tx.run(
            "INSERT INTO events.outbox (org_id, topic, message_key, payload)"
            " VALUES (:org, 'nobody.reads', 'k', '{}')",
            org=org,
        )
        await tx.conn.rollback()


async def test_role_and_organization_do_not_leak_to_the_next_transaction() -> None:
    from core.kit.config import settings

    # A pool of its own, so the next transaction surely gets the same connection
    db = Database(settings().database_url)
    async with db.transaction(Module.WORK, org_id=uuid7(), user_id=uuid7()) as tx:
        pid = await tx.conn.scalar(text("SELECT pg_backend_pid()"))
    async with db.engine.connect() as conn:
        row = (
            await conn.execute(
                text(
                    "SELECT pg_backend_pid(), current_user,"
                    " coalesce(current_setting('app.org_id', true), '')"
                )
            )
        ).one()
        assert tuple(row) == (pid, "core_app", "")
    await db.close()


async def test_every_tenant_table_has_forced_row_security(db: Database) -> None:
    """Any table with org_id must enable AND force row security, whichever module adds it."""
    from sqlalchemy import create_engine

    from core.kit.config import settings

    with create_engine(settings().owner_database_url).connect() as conn:
        exposed = conn.execute(
            text(
                "SELECT c.oid::regclass::text FROM pg_class c JOIN pg_attribute a"
                " ON a.attrelid = c.oid AND a.attname = 'org_id' AND NOT a.attisdropped"
                " JOIN pg_namespace n ON n.oid = c.relnamespace"
                " WHERE c.relkind IN ('r', 'p') AND n.nspname NOT IN ('pg_catalog')"
                " AND NOT (c.relrowsecurity AND c.relforcerowsecurity)"
                # No module role can read the log, so it is not a tenant table
                " AND c.oid <> 'events.event_log'::regclass"
            )
        ).scalars()
        assert list(exposed) == []


async def test_no_foreign_key_crosses_a_schema(db: Database) -> None:
    from sqlalchemy import create_engine

    from core.kit.config import settings

    with create_engine(settings().owner_database_url).connect() as conn:
        crossing = conn.execute(
            text(
                "SELECT k.conname FROM pg_constraint k JOIN pg_class a ON a.oid = k.conrelid"
                " JOIN pg_class b ON b.oid = k.confrelid"
                " WHERE k.contype = 'f' AND a.relnamespace <> b.relnamespace"
            )
        ).scalars()
        assert list(crossing) == []
