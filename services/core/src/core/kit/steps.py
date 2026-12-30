"""Runs the steps of a program that works by itself, such as Background, until told to stop."""

import asyncio
import contextlib
import signal
from collections.abc import Awaitable, Callable, Sequence

from core.kit.logs import log
from core.kit.pulse import Pulse


async def forever(
    name: str,
    step: Callable[[], Awaitable[int]],
    *,
    idle: float,
    pulse: Pulse,
    wake: asyncio.Event | None = None,
) -> None:
    """Run a step again at once while it finds work. Back off while it fails."""
    wait = 1.0
    while True:
        try:
            if wake is not None:
                # Before the step, so a wake-up that arrives during it is not lost
                wake.clear()
            found = await step()
            wait = 1.0
            await pulse.ran(name, idle)
            if found:
                continue
            if wake is None:
                await asyncio.sleep(idle)
            else:
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(wake.wait(), idle)
        except Exception as e:
            log.exception("background step failed", extra={"step": name, "retry_in": wait})
            await pulse.failed(name, idle, e)
            await asyncio.sleep(wait)
            wait = min(wait * 2, 30.0)


async def until_told_to_stop(tasks: Sequence[asyncio.Task[None]]) -> None:
    stop = asyncio.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        asyncio.get_running_loop().add_signal_handler(sig, stop.set)
    await stop.wait()
    for t in tasks:
        t.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)
