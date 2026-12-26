"""Background: the relay, the event readers and scheduled cleaning.

python -m core.background            run everything
python -m core.background replay R   try the held events of reader R again
"""

import asyncio
import signal
import sys
from collections.abc import Awaitable, Callable

import valkey.asyncio as valkey

from core.identity.service import MembershipGrants
from core.kit import logs, tracing
from core.kit.config import settings
from core.kit.db import engine
from core.kit.events import Reader, Relay, clean_up
from core.kit.logs import log
from core.kit.runtime import Runtime
from core.realtime import RealtimeFeed
from core.work.service import ProjectGrants

IDLE = 0.1


async def _forever(name: str, step: Callable[[], Awaitable[int]], idle: float = IDLE) -> None:
    """Run a step again at once while it finds work. Back off while it fails."""
    wait = 1.0
    while True:
        try:
            found = await step()
            wait = 1.0
            if not found:
                await asyncio.sleep(idle)
        except Exception:
            log.exception("background step failed", extra={"step": name, "retry_in": wait})
            await asyncio.sleep(wait)
            wait = min(wait * 2, 30.0)


async def main(argv: list[str]) -> None:
    s = settings()
    logs.configure(s.cell)
    tracing.configure("background", s.otlp_endpoint)
    run = await Runtime.start()
    relay_engine = engine(s.relay_database_url)
    bus = valkey.Valkey.from_url(s.valkey_url, socket_timeout=2, socket_connect_timeout=2)

    membership = MembershipGrants(relay_engine, run.db)
    projects = ProjectGrants(relay_engine, run.db)
    membership.authz = projects.authz = run.authz
    feed = RealtimeFeed(relay_engine, run.db)
    feed.bus = bus
    readers: list[Reader] = [membership, projects, feed]

    if argv[:1] == ["replay"]:
        reader = next(r for r in readers if r.name == argv[1])
        worked, failed = await reader.replay_held()
        log.info("replayed held events", extra={"worked": worked, "still_failing": failed})
        return

    async def clean() -> int:
        await clean_up(relay_engine)
        return 0

    log.info("background started")
    tasks = [asyncio.create_task(_forever("relay", Relay(relay_engine).run_once))]
    tasks += [asyncio.create_task(_forever(r.name, r.run_once)) for r in readers]
    tasks.append(asyncio.create_task(_forever("clean up", clean, idle=3600)))
    stop = asyncio.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        asyncio.get_running_loop().add_signal_handler(sig, stop.set)
    await stop.wait()
    for t in tasks:
        t.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)
    await bus.aclose()
    await relay_engine.dispose()
    await run.close()


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1:]))
