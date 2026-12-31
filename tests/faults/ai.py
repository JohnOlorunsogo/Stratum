"""AI while its worker is killed, its model falls silent, or somebody switches it off.

Everything here is real but the model: scripts/stand-in-model.mjs, behind a line of our own that can
fall silent, counts what goes to the model, and sees when a call to it ends.
"""

import asyncio
import contextlib
import subprocess
import sys
import time
from collections.abc import Awaitable, Callable
from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import UUID, uuid7

import httpx
from sqlalchemy import text

from core.identity import accounts, organizations, sessions
from core.kit.config import settings
from core.kit.db import Module, engine
from core.kit.runtime import Runtime

LINE, MODEL = 58101, 58102
SCRIPT = "../../scripts/stand-in-model.mjs"


class Line:
    """Between the worker and its model. Each call is a connection of its own."""

    def __init__(self) -> None:
        # Counts for calls that come from now on. Those that came before stay as they are
        self.silent = False
        self.came = self.open = 0

    async def take(self, asks: asyncio.StreamReader, answers: asyncio.StreamWriter) -> None:
        self.came += 1
        self.open += 1
        ends = [answers]
        try:
            if self.silent:
                # Nothing comes back. This ends when whoever asked gives up
                while await asks.read(65536):
                    pass
                return
            back, to = await asyncio.open_connection("127.0.0.1", MODEL)
            ends.append(to)
            both = [asyncio.create_task(_pass_on(*x)) for x in ((asks, to), (back, answers))]
            await asyncio.wait(both, return_when=asyncio.FIRST_COMPLETED)
            for one in both:
                one.cancel()
            await asyncio.gather(*both, return_exceptions=True)
        except ConnectionError:
            # Of a worker that was killed
            pass
        finally:
            self.open -= 1
            for end in ends:
                end.close()


async def _pass_on(come: asyncio.StreamReader, go: asyncio.StreamWriter) -> None:
    while part := await come.read(65536):
        go.write(part)
        await go.drain()


async def within(
    seconds: float, so: Callable[[], Awaitable[bool]], every: float = 0.1
) -> float | None:
    """After how long it was so. None: not in time. Questions to Core are for `every` second or
    less often: it lets a person ask 600 times a minute."""
    began = time.monotonic()
    while (passed := time.monotonic() - began) < seconds:
        if await so():
            return passed
        await asyncio.sleep(every)
    return None


async def ai(
    http: httpx.AsyncClient, run: Runtime, org: UUID, owner: UUID, check: Callable[..., None]
) -> None:
    """`http` is signed in as the owner, a moment ago."""
    print("AI: its worker killed, its model silent, and switched off")
    base = f"/v1/orgs/{org}"
    today = datetime.now(UTC).date()
    line = Line()
    listening = await asyncio.start_server(line.take, "127.0.0.1", LINE)
    model = subprocess.Popen(["node", SCRIPT, str(MODEL)], stdout=subprocess.PIPE)
    assert model.stdout
    model.stdout.readline()
    owners = engine(settings().owner_database_url)
    worker: subprocess.Popen[bytes] | None = None

    def start() -> subprocess.Popen[bytes]:
        return subprocess.Popen(
            [sys.executable, "-m", "core.ai_worker"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

    def kill(p: subprocess.Popen[bytes]) -> None:
        p.kill()
        p.wait()

    async def send(method: str, to: str, want: int, by: httpx.AsyncClient = http, **kw: Any) -> Any:
        r = await by.request(method, f"{base}{to}", **kw)
        assert r.status_code == want, f"{method} {to}: {r.status_code} {r.text}"
        return r.json() if r.content else None

    async def stop_all(stopped: bool) -> None:
        """What the operator console does."""
        async with owners.begin() as conn:
            await conn.execute(
                text("UPDATE ai.stop SET stopped = true, let_in = CAST(:let AS uuid[])"),
                {"let": [] if stopped else [org]},
            )

    async def switch(on: bool) -> None:
        now = await send("GET", "/ai/setting", 200)
        match = {"If-Match": f'"{now["version"]}"'}
        await send("PATCH", "/ai/setting", 200, json={"on": on}, headers=match)

    async def asked(project: str) -> str:
        made = await send(
            "POST", "/ai/runs", 202, json={"feature": "status_draft", "project_id": project}
        )
        return str(made["id"])

    async def end_of(run_id: str) -> tuple[str, str | None]:
        found = await send("GET", f"/ai/runs/{run_id}", 200)
        return found["state"], found["why"]

    async def calls(n: int) -> bool:
        return line.open == n

    projects = [
        (await send("POST", "/projects", 201, json={"name": n, "code": n}))["id"]
        for n in ("AIA", "AIB")
    ]
    await send("POST", "/tasks", 201, json={"project_id": projects[1], "title": "Something new"})

    # A client, who decides about milestones
    async with run.db.transaction(Module.IDENTITY, org_id=None) as tx:
        email = f"{uuid7()}@client.test"
        client_id = await accounts.create(tx, email=email, name="Cleo")
        theirs = await sessions.start(tx, client_id, ["passkey"], strong=True, device=None)
    async with run.db.transaction(Module.IDENTITY, org_id=org, user_id=owner) as tx:
        await organizations.add_member(tx, run.authz, client_id, "guest", [])
    await send("POST", f"/projects/{projects[0]}/clients", 200, json={"email": email})
    weeks = iter(range(1, 9))

    async def core_works(when: str) -> None:
        """Tasks, time and approvals, from asking to deciding."""
        slowest, week = 0.0, _monday(today) - timedelta(weeks=next(weeks))

        async def do(*what: Any, **kw: Any) -> Any:
            nonlocal slowest
            began = time.monotonic()
            found = await send(*what, **kw)
            slowest = max(slowest, time.monotonic() - began)
            return found

        try:
            task = await do(
                "POST", "/tasks", 201,
                json={"project_id": projects[0], "title": "Go live", "milestone": True},
            )  # fmt: skip
            await do(
                "PATCH", f"/tasks/{task['id']}", 200,
                json={"title": "Launch"}, headers={"If-Match": f'"{task["version"]}"'},
            )  # fmt: skip
            hour = {"project_id": projects[0], "task_id": task["id"], "seconds": 3600}
            await do("POST", "/time-entries", 201, json=hour | {"worked_on": week.isoformat()})
            sent = await do("POST", f"/weeks/{week}/submit", 200)
            sheet = sent["timesheets"][0]
            match = {"If-Match": f'"{sheet["version"]}"'}
            await do("POST", f"/timesheets/{sheet['id']}/approve", 200, headers=match)
            wanted = await do("POST", "/approvals", 201, json={"task_id": task["id"]})
            await do(
                "POST", f"/portal/approvals/{wanted['id']}/decide", 204, by=client,
                json={"round": 1, "decision": "approved"},
            )  # fmt: skip
        except (AssertionError, httpx.HTTPError) as e:
            check(f"tasks, time and approvals work {when}", False, repr(e))
        else:
            check(f"tasks, time and approvals work {when}", slowest < 2, f"({slowest:.1f} s)")

    client = httpx.AsyncClient(base_url=http.base_url, timeout=10)
    client.cookies.set("access", theirs.access)
    try:
        await stop_all(False)
        await switch(True)
        worker = start()
        await send(
            "POST", "/ai/connections", 201,
            json={
                "speaks": "openai", "address": f"http://127.0.0.1:{LINE}/v1",
                "model": "tells", "key": "never-real",
            },
        )  # fmt: skip

        async def tested() -> bool:
            [found] = (await send("GET", "/ai/connections", 200))["items"]
            return found["test"]["level"] not in (None, "not_enough")

        took = await within(60, tested, 1)
        check("the worker tests a new model", took is not None)

        kill(worker)
        waits = await asked(projects[0])
        await core_works("with the AI worker killed")
        state = await end_of(waits)
        check("a request waits meanwhile", state == ("waiting", None), state)
        worker = start()

        def done(run_id: str) -> Callable[[], Awaitable[bool]]:
            async def ended() -> bool:
                return (await end_of(run_id))[0] not in ("waiting", "running")

            return ended

        took = await within(30, done(waits), 1)
        state = await end_of(waits)
        check("and is done once the worker is back", state == ("done", None), state)

        line.silent = True
        first = await asked(projects[0])
        assert await within(20, lambda: calls(1)) is not None, "nothing came to the model"
        await core_works("with a silent model")
        kill(worker)
        assert await within(5, lambda: calls(0)) is not None
        worker = start()
        second, began = await asked(projects[1]), time.monotonic()
        assert await within(20, lambda: calls(1)) is not None, "nothing came to the model"
        line.silent = False
        await within(60, done(first), 1)
        state = await end_of(first)
        check(
            "a request of a killed worker is done by the next",
            state == ("done", None), (*state, f"after {time.monotonic() - began:.0f} s"),
        )  # fmt: skip
        await within(130 - (time.monotonic() - began), done(second), 1)
        state = await end_of(second)
        check(
            "one that the model never answers ends, and says why",
            state == ("failed", "slow"), (*state, f"after {time.monotonic() - began:.0f} s"),
        )  # fmt: skip

        for who, off, on in (
            ("the operators stop AI", lambda: stop_all(True), lambda: stop_all(False)),
            ("AI is switched off", lambda: switch(False), lambda: switch(True)),
        ):
            line.silent = True
            going = await asked(projects[0])
            assert await within(20, lambda: calls(1)) is not None, "nothing came to the model"
            before, began = line.came, time.monotonic()
            await off()
            took = await within(60, lambda: calls(0))
            check(
                f"when {who}, the call ends within 60 s", took is not None, f"({took or 0:.1f} s)"
            )
            await within(max(60 - (time.monotonic() - began), 1), done(going), 1)
            state = await end_of(going)
            check("  the request too, and says why", state == ("failed", "off"), state)
            line.silent = False
            r = await http.post(
                f"{base}/ai/runs", json={"feature": "status_draft", "project_id": projects[0]}
            )
            check("  nobody can ask for another", r.json().get("code") == "ai_off", r.status_code)
            # Longer than anything here waits before it tries again
            await asyncio.sleep(12)
            check("  and nothing more goes to the model", line.came == before)
            await on()
    finally:
        async with owners.begin() as conn:
            await conn.execute(text("UPDATE ai.stop SET stopped = true, let_in = '{}'"))
        await owners.dispose()
        await client.aclose()
        for p in (worker, model):
            if p and p.poll() is None:
                p.terminate()
                with contextlib.suppress(subprocess.TimeoutExpired):
                    p.wait(10)
                if p.poll() is None:
                    kill(p)
        listening.close()


def _monday(day: date) -> date:
    return day - timedelta(days=day.weekday())
