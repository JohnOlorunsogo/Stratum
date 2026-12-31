import os
import socket
import subprocess

# Tests run in several processes at once (`make unit`), each with a database, a cache and a store
# of permissions to itself, so none can disturb another
WORKER = os.environ.get("PYTEST_XDIST_WORKER", "gw0").removeprefix("gw")
HOST = f"127.0.0.1:54329/core_test{'' if WORKER == '0' else f'_{WORKER}'}"
os.environ |= {
    "CORE_ENV": "test",
    "CORE_DATABASE_URL": f"postgresql+psycopg://core_app:dev_app@{HOST}",
    "CORE_RELAY_DATABASE_URL": f"postgresql+psycopg://core_relay:dev_relay@{HOST}",
    "CORE_OPERATOR_DATABASE_URL": f"postgresql+psycopg://core_operator:dev_operator@{HOST}",
    "CORE_OWNER_DATABASE_URL": f"postgresql+psycopg://core_owner:dev_owner@{HOST}",
    "CORE_VALKEY_URL": f"valkey://127.0.0.1:56380/{int(WORKER) + 1}",
    "CORE_OPENFGA_STORE": f"stratum-test-{WORKER}",
}

from collections.abc import AsyncIterator, Iterator  # noqa: E402
from datetime import timedelta  # noqa: E402
from pathlib import Path  # noqa: E402
from typing import Any  # noqa: E402

import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncEngine  # noqa: E402
from valkey import Valkey  # noqa: E402

from core.app import create_app  # noqa: E402
from core.collaboration.activity import ActivityFeed  # noqa: E402
from core.collaboration.following import ApprovalsFollow  # noqa: E402
from core.identity.public import Mail  # noqa: E402
from core.kit import keys  # noqa: E402
from core.kit.config import settings  # noqa: E402
from core.kit.db import Database, engine  # noqa: E402
from core.kit.events import Relay  # noqa: E402
from core.notification import service  # noqa: E402
from core.notification.following import NoticeWriter  # noqa: E402
from core.work.approved import ApprovedMilestones  # noqa: E402
from tests.world import World  # noqa: E402


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """The pipeline shares the tests out over machines. All parts together are all tests."""
    if part := os.environ.get("CORE_TESTS_PART"):
        nth, of = map(int, part.split("/"))
        items[:] = items[nth - 1 :: of]


@pytest.fixture(scope="session", autouse=True)
def _migrated() -> None:
    command.upgrade(Config("alembic.ini"), "head")
    # Attempts counted by an earlier run would refuse this one
    with Valkey.from_url(settings().valkey_url) as valkey:
        valkey.flushdb()
    # Readers start from the beginning, so events left by earlier runs would slow every test
    with create_engine(settings().owner_database_url).begin() as conn:
        conn.execute(
            text(
                "TRUNCATE events.outbox, events.event_log, events.handled, events.held,"
                " events.reader_position"
            )
        )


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


@pytest.fixture(scope="session")
async def world() -> AsyncIterator[World]:
    # The people shared by all tests sign in once, and a whole run can outlast a token
    keys.ACCESS_LENGTH = timedelta(hours=3)
    app = create_app()
    async with app.router.lifespan_context(app):
        w = World(app)
        w.a, w.b = await w.org("Alpha"), await w.org("Beta")
        yield w


@pytest.fixture
def sent(monkeypatch: pytest.MonkeyPatch) -> list[Mail]:
    box: list[Mail] = []
    monkeypatch.setattr(service, "send", lambda mail, _: box.append(mail))
    return box


@pytest.fixture
async def follow(world: World, db: Database, relay_engine: AsyncEngine) -> Any:
    async def run() -> None:
        while await Relay(relay_engine).run_once():
            pass
        reader = NoticeWriter(relay_engine, db)
        reader.runtime = world.run
        reader.retries = ()  # type: ignore[misc]
        while await reader.run_once():
            pass
        assert await reader.replay_held() == (0, 0)

    return run


@pytest.fixture
async def settle(world: World, db: Database, relay_engine: AsyncEngine) -> Any:
    """What follows from an approval: the task it is about, and the activity."""

    async def run() -> None:
        kinds: tuple[Any, ...] = (ApprovalsFollow, ApprovedMilestones, ActivityFeed)
        # What one does can be what another waits for
        for _ in range(2):
            while await Relay(relay_engine).run_once():
                pass
            for kind in kinds:
                reader = kind(relay_engine, db)
                reader.runtime = world.run
                while await reader.run_once():
                    pass
                assert await reader.replay_held() == (0, 0)

    return run


@pytest.fixture(scope="session")
def model() -> Iterator[str]:
    """The same one that `make dev` runs."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    script = Path(__file__).parents[3] / "scripts/stand-in-model.mjs"
    with subprocess.Popen(
        ["node", script, str(port)], env={"PATH": os.environ["PATH"]}, stdout=subprocess.PIPE
    ) as node:
        assert node.stdout
        node.stdout.readline()
        yield f"http://127.0.0.1:{port}"
        node.terminate()
