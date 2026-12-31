"""The AI worker is a program of its own, beside Background."""

import asyncio
import sys

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from core.kit.pulse import Pulse
from tests.test_ai import _stopped_again  # noqa: F401
from tests.test_ai_connections import KEY, add, on, there
from tests.world import World


async def jobs(engine: AsyncEngine) -> set[str]:
    async with engine.connect() as conn:
        return set(await conn.scalars(text("SELECT name FROM events.job WHERE ran_at IS NOT NULL")))


async def test_each_program_forgets_only_its_own_steps(relay_engine: AsyncEngine) -> None:
    background, ai = Pulse(relay_engine, "background"), Pulse(relay_engine, "ai")
    await background.ran("sweeping", 60)
    await ai.ran("thinking", 60)
    await background.begin()
    assert "sweeping" not in await jobs(relay_engine)
    assert "thinking" in await jobs(relay_engine)
    await background.ran("sweeping again", 60)
    await ai.begin()
    assert "thinking" not in await jobs(relay_engine)
    assert "sweeping again" in await jobs(relay_engine)


async def test_it_starts_says_that_it_works_and_stops_when_told(relay_engine: AsyncEngine) -> None:
    await Pulse(relay_engine, "ai").begin()
    process = await asyncio.create_subprocess_exec(sys.executable, "-m", "core.ai_worker")
    try:
        async with asyncio.timeout(30):
            while "model tests 1" not in await jobs(relay_engine):
                assert process.returncode is None
                await asyncio.sleep(0.1)
            process.terminate()
            assert await process.wait() == 0
    finally:
        if process.returncode is None:
            process.kill()


async def test_it_tests_a_model_that_was_added(world: World, model: str) -> None:
    org = await on(world, "Really runs")
    await add(org, speaks="anthropic", address=model, model="blind", key=KEY)
    process = await asyncio.create_subprocess_exec(sys.executable, "-m", "core.ai_worker")
    try:
        async with asyncio.timeout(40):
            while (test := (await there(org))["items"][0]["test"])["testing"]:
                assert process.returncode is None
                await asyncio.sleep(0.2)
    finally:
        process.terminate()
        await process.wait()
    assert (test["level"], test["trouble"]) == ("full", None)
