"""The AI worker: python -m core.ai_worker

The only program that will call models. They take seconds to minutes, so here a slow one holds up
nothing else, and everything else goes on without this program.
"""

import asyncio

from core.kit import logs, measures, tracing
from core.kit.config import settings
from core.kit.db import Module, engine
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

    async def ready() -> int:
        """There is no work for it yet. This tells operators that it runs and reaches its data."""
        async with run.db.transaction(Module.AI, org_id=None) as tx:
            await tx.value("SELECT 1")
        return 0

    pulse = Pulse(relay_engine, "ai")
    await pulse.begin()
    log.info("AI worker started")
    await until_told_to_stop(
        [asyncio.create_task(forever("AI worker", ready, idle=30, pulse=pulse))]
    )
    await relay_engine.dispose()
    await run.close()


if __name__ == "__main__":
    asyncio.run(main())
