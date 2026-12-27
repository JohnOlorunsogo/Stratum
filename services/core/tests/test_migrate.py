"""Going back to the version before must not stop at a database that is already newer."""

from collections.abc import Iterator
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, make_url, text

from core.kit.config import settings
from core.migrate import migrate


@pytest.fixture
def empty() -> Iterator[str]:
    here = make_url(settings().owner_database_url)
    name = f"migrate_{uuid4().hex[:8]}"
    admin = create_engine(
        here.set(username="postgres", password="dev_superuser", database="postgres"),
        isolation_level="AUTOCOMMIT",
    )
    with admin.connect() as conn:
        conn.execute(text(f"CREATE DATABASE {name} OWNER core_owner"))
    try:
        yield here.set(database=name).render_as_string(hide_password=False)
    finally:
        with admin.connect() as conn:
            conn.execute(text(f"DROP DATABASE {name} WITH (FORCE)"))
        admin.dispose()


def test_up_to_date_twice_and_newer_left_alone(empty: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CORE_OWNER_DATABASE_URL", empty)
    settings.cache_clear()
    try:
        assert migrate(empty)
        assert migrate(empty)
        engine = create_engine(empty)
        with engine.begin() as conn:
            assert conn.scalar(text("SELECT to_regclass('work.task') IS NOT NULL"))
            conn.execute(text("UPDATE alembic_version SET version_num = 'from_tomorrow'"))
        assert not migrate(empty)
        with engine.connect() as conn:
            assert conn.scalar(text("SELECT version_num FROM alembic_version")) == "from_tomorrow"
        engine.dispose()
    finally:
        settings.cache_clear()
