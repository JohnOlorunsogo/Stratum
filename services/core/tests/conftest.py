import os

HOST = "127.0.0.1:54329/core_test"
os.environ |= {
    "CORE_ENV": "test",
    "CORE_DATABASE_URL": f"postgresql+psycopg://core_app:dev_app@{HOST}",
    "CORE_RELAY_DATABASE_URL": f"postgresql+psycopg://core_relay:dev_relay@{HOST}",
    "CORE_OWNER_DATABASE_URL": f"postgresql+psycopg://core_owner:dev_owner@{HOST}",
    "CORE_VALKEY_URL": "valkey://127.0.0.1:56380/1",
    "CORE_OPENFGA_STORE": "delivery-platform-test",
}

from collections.abc import AsyncIterator  # noqa: E402

import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncEngine  # noqa: E402

from core.kit.config import settings  # noqa: E402
from core.kit.db import Database, engine  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def _migrated() -> None:
    command.upgrade(Config("alembic.ini"), "head")


@pytest.fixture(scope="session")
async def db() -> AsyncIterator[Database]:
    database = Database(settings().database_url)
    yield database
    await database.close()


@pytest.fixture(scope="session")
async def relay_engine() -> AsyncIterator[AsyncEngine]:
    e = engine(settings().relay_database_url)
    yield e
    await e.dispose()
