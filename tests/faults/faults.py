"""Break real processes and check what the blueprint promises (failure table, Phase 0 gate).

Runs its own Core, Background and AI worker on the test database, so a running `make dev` is left
alone, except that the permission engine is paused for a few seconds.
"""

import asyncio
import os
import signal
import subprocess
import sys
import tempfile
import time
from datetime import UTC, datetime
from typing import Any
from uuid import uuid7

import httpx
from sqlalchemy import text

HOST = "127.0.0.1:54329/core_test"
os.environ |= {
    "CORE_ENV": "test",
    "CORE_DATABASE_URL": f"postgresql+psycopg://core_app:dev_app@{HOST}",
    "CORE_RELAY_DATABASE_URL": f"postgresql+psycopg://core_relay:dev_relay@{HOST}",
    "CORE_OWNER_DATABASE_URL": f"postgresql+psycopg://core_owner:dev_owner@{HOST}",
    "CORE_VALKEY_URL": "valkey://127.0.0.1:56380/3",
    "CORE_OPENFGA_STORE": "stratum-test",
    "CORE_OTLP_ENDPOINT": "",
}

from core.background import READERS  # noqa: E402
from core.identity import accounts, organizations, passwords, sessions, totp  # noqa: E402
from core.identity.accounts import New  # noqa: E402
from core.kit.config import settings  # noqa: E402
from core.kit.db import Module, engine  # noqa: E402
from core.kit.runtime import Runtime  # noqa: E402

from ai import ai  # noqa: E402

URL = "http://127.0.0.1:58100"
MAIL = "http://127.0.0.1:58025/api/v1"
PASSWORD, APP_SECRET = "only for this check, never real", os.urandom(20)
# All that the core actions must do without (AVL-5). Live updates, emails, files and their checks,
# single sign-on through SAML, traces
SPARE = ["valkey", "mailpit", "garage", "clamav", "gotenberg", "polis", "jaeger"]
COMPOSE = ["docker", "compose", "-f", "../../infra/compose/compose.yaml"]
failures = 0


def check(what: str, ok: bool, detail: object = "") -> None:
    global failures
    failures += not ok
    print(f"  {'ok  ' if ok else 'FAIL'} {what} {detail}")


def background() -> subprocess.Popen[bytes]:
    return subprocess.Popen(
        [sys.executable, "-m", "core.background"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


async def main() -> None:
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], check=True)
    # What other suites left unread would take the readers longer than this check lasts
    owner_engine = engine(settings().owner_database_url)
    async with owner_engine.begin() as conn:
        await conn.execute(text("TRUNCATE events.outbox, events.event_log, events.handled"))
        # Their models are long gone, and trying them out again would keep the AI worker busy
        await conn.execute(text("TRUNCATE ai.connection, ai.run CASCADE"))
    await owner_engine.dispose()
    said = tempfile.TemporaryFile("w+")
    core = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "--factory", "core.app:create_app", "--port", "58100",
         "--no-access-log"],
        stdout=said,
        stderr=subprocess.STDOUT,
    )  # fmt: skip
    run = await Runtime.start()
    relay_engine = engine(settings().relay_database_url)
    worker: subprocess.Popen[bytes] | None = None
    try:
        email = f"{uuid7()}@example.test"
        async with run.db.transaction(Module.IDENTITY, org_id=None) as tx:
            owner = await accounts.create(tx, email=email, name="Fay")
            made = await passwords.make(PASSWORD)
            await accounts.add_method(tx, owner, New("password", secret_hash=made))
            await accounts.add_method(tx, owner, New("totp", totp_secret=APP_SECRET))
            tokens = await sessions.start(tx, owner, ["passkey"], strong=True, device=None)
        org = (
            await organizations.create(run.db, run.authz, name="Faults", owner=owner, check=False)
        ).id
        async with httpx.AsyncClient(base_url=URL, timeout=10) as http:
            for _ in range(100):
                try:
                    await http.get("/health")
                    break
                except httpx.TransportError:
                    await asyncio.sleep(0.1)
            http.cookies.set("access", tokens.access)
            made = await http.post(f"/v1/orgs/{org}/projects", json={"name": "P", "code": "PP"})
            project = made.json()["id"]

            async def task(i: int) -> str:
                r = await http.post(
                    f"/v1/orgs/{org}/tasks", json={"project_id": project, "title": f"T{i}"}
                )
                assert r.status_code == 201, r.text
                for version in (1, 2):
                    r = await http.patch(
                        f"/v1/orgs/{org}/tasks/{r.json()['id']}",
                        json={"title": f"T{i} v{version + 1}"},
                        headers={"If-Match": f'"{version}"'},
                    )
                    assert r.status_code == 200, r.text
                return str(r.json()["id"])

            print("Relay and readers down, then killed again and again while catching up")
            saved = []
            for i in range(0, 100, 10):
                saved += await asyncio.gather(*(task(j) for j in range(i, i + 10)))
            check("changes keep saving with Background down", len(saved) == 100)

            async def counts() -> tuple[int, int]:
                async with relay_engine.connect() as conn:
                    row = (
                        await conn.execute(
                            text(
                                "SELECT (SELECT count(*) FROM events.outbox"
                                "         WHERE org_id = :o AND published_at IS NULL),"
                                " (SELECT count(*) FROM events.handled h"
                                "   JOIN events.event_log l ON l.event_id = h.event_id"
                                "   WHERE l.org_id = :o AND h.reader = 'realtime.feed')"
                            ),
                            {"o": org},
                        )
                    ).one()
                    return row[0], row[1]

            async def unhandled() -> dict[str, tuple[int, int]]:
                """Readers whose count differs from the events on the topics they follow."""
                async with relay_engine.connect() as conn:
                    found = {}
                    for name, topics in READERS.items():
                        row = (
                            await conn.execute(
                                text(
                                    "SELECT count(*), count(h.event_id) FROM events.event_log l"
                                    " LEFT JOIN events.handled h"
                                    "   ON h.event_id = l.event_id AND h.reader = :reader"
                                    " WHERE l.org_id = :o AND l.topic = ANY(:topics)"
                                ),
                                {"o": org, "reader": name, "topics": list(topics)},
                            )
                        ).one()
                        if row[0] != row[1]:
                            found[name] = (row[1], row[0])
                    return found

            waiting, _ = await counts()
            check("events wait in the outbox", waiting >= 300, f"({waiting} waiting)")
            midway = 0
            for _ in range(6):
                worker = background()
                before = (await counts())[1]
                for _ in range(400):
                    await asyncio.sleep(0.01)
                    if (await counts())[1] > before + 5:
                        break
                worker.send_signal(signal.SIGKILL)
                worker.wait()
                midway += before < (await counts())[1] < 301
            check("kills landed while events were being handled", midway >= 3, f"({midway} of 6)")
            worker = background()
            deadline = time.monotonic() + 30
            while time.monotonic() < deadline:
                waiting, _ = await counts()
                if waiting == 0 and not await unhandled():
                    break
                await asyncio.sleep(0.1)
            async with relay_engine.connect() as conn:
                rows = (
                    await conn.execute(
                        text(
                            "SELECT position, key_seq, message_key, envelope->>'subject' AS subject,"
                            " (envelope->'data'->>'version')::int AS version FROM events.event_log"
                            " WHERE org_id = :o ORDER BY position"
                        ),
                        {"o": org},
                    )
                ).all()
                held = await conn.scalar(
                    text("SELECT count(*) FROM events.held WHERE envelope->>'orgid' = :o"),
                    {"o": str(org)},
                )
                span = (
                    await conn.execute(
                        text(
                            "SELECT max(position) - min(position) + 1, count(*) FROM events.event_log"
                        )
                    )
                ).one()
            mine = [r for r in rows if r.message_key == project]
            check("every event is in the log exactly once", len(mine) == 301, f"({len(mine)})")
            check("numbers have no gaps", [r.key_seq for r in mine] == list(range(1, 302)))
            check("log positions have no gaps", span[0] == span[1])
            order = all([r.version for r in mine if r.subject == t] == [1, 2, 3] for t in saved)
            check("each task's events are in order", order)
            left = await unhandled()
            check(
                f"all {len(READERS)} readers handled each of their events once",
                not left,
                left or "",
            )
            check("no event is held back", held == 0, f"({held} held)")

            print("Permission engine down")
            path = f"/v1/orgs/{org}/tasks/{saved[0]}"
            assert (await http.get(path)).status_code == 200
            subprocess.run([*COMPOSE, "pause", "openfga"], check=True, capture_output=True)
            try:
                r = await http.get(path)
                check("a recent read continues", r.status_code == 200, r.status_code)
                r = await http.patch(path, json={"title": "No"}, headers={"If-Match": '"3"'})
                check("a change is refused", r.status_code == 503, r.json()["code"])
                r = await http.get(f"/v1/orgs/{org}/projects")
                check("an answer that is not known is refused", r.status_code == 503)
            finally:
                subprocess.run([*COMPOSE, "unpause", "openfga"], check=True, capture_output=True)
            r = await http.patch(path, json={"title": "Yes"}, headers={"If-Match": '"3"'})
            check("changes work again afterwards", r.status_code == 200, r.status_code)

            print("Everything down that the core actions do not need")
            subprocess.run([*COMPOSE, "pause", *SPARE], check=True, capture_output=True)
            stranger = f"{uuid7()}@example.test"
            try:
                slowest = 0.0

                async def act(what: str, wanted: int, method: str, to: str, **kw: Any) -> Any:
                    nonlocal slowest
                    began = time.monotonic()
                    r = await http.request(method, to, **kw)
                    slowest = max(slowest, time.monotonic() - began)
                    check(what, r.status_code == wanted, r.status_code)
                    return r

                http.cookies.clear()
                who = {"email": email, "password": PASSWORD}
                r = await act("a password is taken", 200, "POST", "/v1/auth/password", json=who)
                step = {"flow": r.json()["flow"], "code": totp.code(APP_SECRET, totp.now())}
                await act("someone signs in", 204, "POST", "/v1/auth/second-factor", json=step)
                await act("tasks open", 200, "GET", f"/v1/orgs/{org}/tasks?project_id={project}")
                await act(
                    "a task is edited", 200, "PATCH", path,
                    json={"title": "Still here"}, headers={"If-Match": '"4"'},
                )  # fmt: skip
                hour = {
                    "project_id": project, "task_id": saved[0], "seconds": 3600,
                    "worked_on": datetime.now(UTC).date().isoformat(),
                }  # fmt: skip
                await act("time is logged", 201, "POST", f"/v1/orgs/{org}/time-entries", json=hour)
                asked = {"email": stranger}
                await act("an email is asked for", 202, "POST", "/v1/auth/sign-up", json=asked)
                check("none of it takes over two seconds", slowest < 2, f"({slowest:.1f} s)")
                await asyncio.sleep(8)
            finally:
                subprocess.run([*COMPOSE, "unpause", *SPARE], check=True, capture_output=True)
            arrived = 0
            for _ in range(300):
                async with httpx.AsyncClient() as mail:
                    found = await mail.get(f"{MAIL}/search", params={"query": f"to:{stranger}"})
                arrived = found.json()["messages_count"]
                if arrived and not await unhandled():
                    break
                await asyncio.sleep(0.2)
            check("the email arrives afterwards, once", arrived == 1, f"({arrived})")
            left = await unhandled()
            check("every reader catches up", not left, left or "")

            await ai(http, run, org, owner, check)
    finally:
        for p in (core, worker):
            if p and p.poll() is None:
                p.terminate()
                p.wait(5)
        if failures or sys.exc_info()[0]:
            said.seek(0)
            print(*(line for line in said if '"level": "error"' in line), sep="")
        await relay_engine.dispose()
        await run.close()
    print(f"\n{'All fault checks passed' if not failures else f'{failures} checks failed'}")
    sys.exit(bool(failures))


asyncio.run(main())
