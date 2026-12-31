"""The AI worker: python -m core.ai_worker

The only program that calls models. They take seconds to minutes, so here a slow one holds up
nothing else, and everything else goes on without this program.
"""

import asyncio

from core.ai import probing, running
from core.kit import logs, measures, tracing
from core.kit.config import settings
from core.kit.db import engine
from core.kit.logs import log
from core.kit.pulse import Pulse
from core.kit.runtime import Runtime
from core.kit.steps import forever, until_told_to_stop


async def main() -> None:
    s = settings()
    logs.configure(s.cell)
    tracing.configure("ai", s.otlp_endpoint)
    measures.serve(s.metrics_port)
    run = await Runtime.start()
    relay_engine = engine(s.relay_database_url)

    async def try_model() -> int:
        return await probing.try_next(relay_engine, run)

    async def look_for_models() -> int:
        return await probing.ask_for_due(relay_engine, run)

    async def forget_tests() -> int:
        return await probing.forget_old(relay_engine)

    async def work() -> int:
        return await running.run_next(relay_engine, run)

    async def forget_runs() -> int:
        return await running.forget_old(relay_engine)

    pulse = Pulse(relay_engine, "ai")
    await pulse.begin()
    log.info("AI worker started")
    await until_told_to_stop(
        [
            asyncio.create_task(forever(name, job, idle=idle, pulse=pulse))
            for name, job, idle in (
                # They mostly wait for models, so several at once cost nothing. Someone sits
                # in front of a screen and waits for these
                ("AI requests 1", work, 1),
                ("AI requests 2", work, 1),
                ("AI requests 3", work, 1),
                ("AI requests 4", work, 1),
                ("AI requests 5", work, 1),
                ("AI requests 6", work, 1),
                ("AI requests 7", work, 1),
                ("AI requests 8", work, 1),
                ("old AI requests", forget_runs, 3600),
                ("model tests 1", try_model, 2),
                ("model tests 2", try_model, 2),
                ("model tests 3", try_model, 2),
                ("model tests 4", try_model, 2),
                ("models to test", look_for_models, 60),
                ("old model tests", forget_tests, 24 * 3600),
            )
        ]
    )
    await relay_engine.dispose()
    await run.close()


if __name__ == "__main__":
    asyncio.run(main())
