"""The speed targets at twice the expected peak (SCL-1): `make load`.

The blueprint's figures give one request a second for 95 people at peak, a tenth of them changes,
and an open screen for one in five. This plays 20 firms of 100 people, doubled: 42 requests a
second and 800 screens, on one Core, one Background and one Realtime, as one server has them. They
run here on the test database, so a running `make dev` is left alone.

Nothing waits for an answer before the next request goes out, as in life: a slow Core gets no rest.
"""

import asyncio
import json
import os
import random
import subprocess
import sys
import time
from collections import defaultdict
from collections.abc import Awaitable, Callable
from typing import Any
from uuid import UUID, uuid7

import httpx
from sqlalchemy import text

HOST = "127.0.0.1:54329/core_test"
VALKEY = "127.0.0.1:56380/3"
os.environ |= {
    "CORE_ENV": "test",
    "CORE_DATABASE_URL": f"postgresql+psycopg://core_app:dev_app@{HOST}",
    "CORE_RELAY_DATABASE_URL": f"postgresql+psycopg://core_relay:dev_relay@{HOST}",
    "CORE_OWNER_DATABASE_URL": f"postgresql+psycopg://core_owner:dev_owner@{HOST}",
    "CORE_VALKEY_URL": f"valkey://{VALKEY}",
    "CORE_OPENFGA_STORE": "stratum-test",
    "CORE_OTLP_ENDPOINT": "",
    "CORE_WEB_ORIGINS": '["http://load.test"]',
}

from core.identity import accounts, organizations, sessions  # noqa: E402
from core.kit.config import settings  # noqa: E402
from core.kit.db import Module, engine  # noqa: E402
from core.kit.runtime import Runtime  # noqa: E402
from core.work import members, tasks  # noqa: E402
from core.work.tasks import Ready, Status  # noqa: E402

FIRMS, PEOPLE, TASKS = 20, 10, 500
A_SECOND, SCREENS = 42, 800
WARM, LASTS = 5, 40
CORE, REALTIME = "http://127.0.0.1:58100", 58101
ORIGIN = "http://load.test"


class Firm:
    def __init__(self, org: UUID, project: dict[str, Any], ids: list[UUID]) -> None:
        self.path, self.org = f"/v1/orgs/{org}", str(org)
        self.project, self.tasks = project["id"], ids
        self.people: list[str] = []
        # Each in an office of its own: one network gets only a part of Core
        self.network = {"X-Forwarded-For": f"10.{random.randrange(256)}.{random.randrange(256)}.9"}


async def grow(run: Runtime, http: httpx.AsyncClient, n: int) -> Firm:
    async def person(name: str) -> tuple[UUID, str]:
        async with run.db.transaction(Module.IDENTITY, org_id=None) as tx:
            who = await accounts.create(tx, email=f"{uuid7()}@load.test", name=name)
            made = await sessions.start(tx, who, ["passkey"], strong=True, device=None)
        return who, made.access

    owner, access = await person("Owner")
    org = (
        await organizations.create(run.db, run.authz, name=f"Firm {n}", owner=owner, check=False)
    ).id
    cookie = {"Cookie": f"access={access}"}
    body = {"name": "Load", "code": "LOAD"}
    project = (await http.post(f"/v1/orgs/{org}/projects", json=body, headers=cookie)).json()
    statuses = [Status(**s) for s in project["statuses"]]
    new = [
        Ready(
            id=uuid7(), parent_id=None, title=f"Task {i}", description=None,
            status=random.choice(statuses), priority=1, owner_id=owner, contributor_ids=[],
            label_ids=[], start_on=None, due_on=None, estimate_secs=None, custom={},
        )
        for i in range(TASKS)
    ]  # fmt: skip
    async with run.db.transaction(Module.WORK, org_id=org, user_id=owner) as tx:
        await tasks.create_many(tx, UUID(project["id"]), new)
    firm = Firm(org, project, [t.id for t in new])
    firm.people.append(access)
    for i in range(1, PEOPLE):
        who, access = await person(f"Person {i}")
        async with run.db.transaction(Module.IDENTITY, org_id=org, user_id=owner) as tx:
            await organizations.add_member(tx, run.authz, who, "member", [])
        async with run.db.transaction(Module.WORK, org_id=org, user_id=owner) as tx:
            await members.add(tx, run.authz, UUID(project["id"]), who, "contributor")
        firm.people.append(access)
    return firm


class Load:
    def __init__(self, http: httpx.AsyncClient, firms: list[Firm]) -> None:
        self.http, self.firms = http, firms
        self.took: defaultdict[str, list[float]] = defaultdict(list)
        self.wrong: list[str] = []
        # When a change was asked for, by the task it is about
        self.asked: dict[str, float] = {}

    async def ask(self, kind: str, who: str, method: str, path: str, **kw: Any) -> httpx.Response:
        [firm] = [f for f in self.firms if path.startswith(f.path)]
        headers = {"Cookie": f"access={who}"} | firm.network | kw.pop("headers", {})
        began = time.perf_counter()
        r = await self.http.request(method, path, headers=headers, **kw)
        self.took[kind].append(time.perf_counter() - began)
        # Two people changing one task is no fault of Core's
        if r.status_code >= 400 and r.status_code != 412:
            self.wrong.append(f"{method} {path.split('?')[0]}: {r.status_code}")
        return r

    async def one(self) -> None:
        firm = random.choice(self.firms)
        who, p = random.choice(firm.people), firm.path
        task = str(random.choice(firm.tasks))
        reads: list[Callable[[], Awaitable[Any]]] = [
            lambda: self.ask("read", who, "GET", f"{p}/tasks?project_id={firm.project}&limit=50"),
            lambda: self.ask("read", who, "GET", f"{p}/tasks/{task}"),
            lambda: self.ask("read", who, "GET", f"{p}/tasks/{task}/history"),
            lambda: self.ask("read", who, "GET", f"{p}/projects"),
            lambda: self.ask("read", who, "GET", f"{p}/projects/{firm.project}"),
            lambda: self.ask("read", who, "GET", f"{p}/my-work"),
        ]
        if random.random() >= 0.1:
            await random.choice(reads)()
            return
        who = firm.people[0]
        now = await self.ask("read", who, "GET", f"{p}/tasks/{task}")
        if now.status_code != 200:
            return
        self.asked[task] = time.perf_counter()
        await self.ask(
            "write", who, "PATCH", f"{p}/tasks/{task}", json={"title": f"T {random.random()}"},
            headers={"If-Match": now.headers["etag"]},
        )  # fmt: skip


async def screens(load: Load, seen: list[float], ready: asyncio.Event) -> None:
    """Each listens to one project, as an open page does. One Node process plays them all."""
    wanted = [
        {"org": f.org, "project": f.project, "access": random.choice(f.people)}
        for f in random.choices(load.firms, k=SCREENS)
    ]
    script = os.path.join(os.path.dirname(__file__), "screens.mjs")
    node = await asyncio.create_subprocess_exec(
        "node", script, f"ws://127.0.0.1:{REALTIME}/v1/realtime", ORIGIN,
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
    )  # fmt: skip
    assert node.stdin and node.stdout
    node.stdin.write(json.dumps(wanted).encode())
    node.stdin.close()
    try:
        async for line in node.stdout:
            word = line.decode().strip()
            if word == "ready":
                ready.set()
            elif word in load.asked:
                seen.append(time.perf_counter() - load.asked[word])
    finally:
        if node.returncode is None:
            node.kill()


async def as_on_a_working_day() -> None:
    """The peak is not that of 10,000 tasks made in one moment: the readers go on from here. And
    the database knows its tables, as it would by itself within a minute."""
    owner = engine(settings().owner_database_url)
    try:
        async with owner.connect() as conn:
            await conn.execution_options(isolation_level="AUTOCOMMIT")
            await conn.execute(text("ANALYZE"))
        while True:
            async with owner.begin() as conn:
                await conn.execute(
                    text(
                        "UPDATE events.reader_position"
                        " SET position = (SELECT position FROM events.log_head)"
                    )
                )
                if not await conn.scalar(
                    text("SELECT EXISTS (SELECT FROM events.outbox WHERE published_at IS NULL)")
                ):
                    break
            await asyncio.sleep(0.2)
    finally:
        await owner.dispose()


def at(share: float, all_: list[float]) -> float:
    return sorted(all_)[int(len(all_) * share)] if all_ else float("inf")


async def main() -> None:
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], check=True)
    # What other suites left unread would be worked off beside this
    owner = engine(settings().owner_database_url)
    async with owner.begin() as conn:
        await conn.execute(text("TRUNCATE events.outbox, events.event_log, events.handled"))
    await owner.dispose()
    # What Core and the others say, for when something is wrong
    said = open(os.environ.get("LOAD_LOG", os.devnull), "w")
    quiet = {"stdout": said, "stderr": said}
    started = [
        subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "--factory", "core.app:create_app",
             "--port", "58100", "--no-access-log"], **quiet,
        ),
        subprocess.Popen([sys.executable, "-m", "core.background"], **quiet),
        subprocess.Popen(
            ["node", "../realtime/src/main.ts"], **quiet,
            env=os.environ | {"REALTIME_PORT": str(REALTIME), "REALTIME_CORE_URL": CORE,
                              "REALTIME_VALKEY_URL": f"redis://{VALKEY}",
                              "REALTIME_ORIGINS": ORIGIN},
        ),
    ]  # fmt: skip
    run = await Runtime.start()
    listening: asyncio.Task[None] | None = None
    try:
        limits = httpx.Limits(max_connections=200, max_keepalive_connections=200)
        async with httpx.AsyncClient(base_url=CORE, timeout=15, limits=limits) as http:
            for _ in range(200):
                try:
                    await http.get("/health")
                    break
                except httpx.TransportError:
                    await asyncio.sleep(0.1)
            began = time.monotonic()
            firms = [await grow(run, http, n) for n in range(FIRMS)]
            load, seen, ready = Load(http, firms), list[float](), asyncio.Event()
            await as_on_a_working_day()
            listening = asyncio.create_task(screens(load, seen, ready))
            await asyncio.wait_for(ready.wait(), 60)
            print(f"{FIRMS} firms and {SCREENS} screens in {time.monotonic() - began:.0f} s")

            going: set[asyncio.Task[None]] = set()
            for i in range((WARM + LASTS) * A_SECOND):
                if i == WARM * A_SECOND:
                    load.took.clear()
                    seen.clear()
                    start = time.perf_counter() - WARM
                elif i == 0:
                    start = time.perf_counter()
                await asyncio.sleep(max(0.0, start + i / A_SECOND - time.perf_counter()))
                t = asyncio.create_task(load.one())
                going.add(t)
                t.add_done_callback(going.discard)
            await asyncio.gather(*going)
            await asyncio.sleep(2)

        ok = True
        for what, all_, most in (
            ("reads", load.took["read"], 0.2), ("writes", load.took["write"], 0.3),
            ("changes on screens", seen, 1.0),
        ):  # fmt: skip
            slow = at(0.95, all_)
            ok &= slow <= most
            print(
                f"  {'ok  ' if slow <= most else 'FAIL'} {what}: 95% within {slow * 1000:.0f} ms,"
                f" half within {at(0.5, all_) * 1000:.0f} ms (at most {most * 1000:.0f}, {len(all_)})"
            )
        print(f"  {'FAIL' if load.wrong else 'ok  '} errors: {len(load.wrong)} {load.wrong[:3]}")
        sys.exit(not ok or bool(load.wrong))
    finally:
        if listening:
            listening.cancel()
            await asyncio.gather(listening, return_exceptions=True)
        for p in started:
            p.terminate()
        for p in started:
            p.wait(15)
        await run.close()


asyncio.run(main())
