"""What a connected model can do is found out by trying, never by believing."""

import asyncio
import time
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from core.ai import asking, probing
from core.ai.asking import ask, ask_at
from core.ai.gate import is_on
from core.ai.probes import Checks, explain, level_of
from core.ai.probing import Trial, long_text, try_next
from core.ai.talk import Answer, ModelError, Place, Question, Said, Speaks
from core.kit.config import settings
from tests.test_ai import _stop, _stopped_again, switch  # noqa: F401
from tests.test_ai_connections import KEY, add, both, like, on, there
from tests.test_ai_runs import identity
from tests.world import Org, World, direct


@pytest.fixture
def at(model: str, speaks: Speaks) -> Place:
    return Place(speaks, model if speaks == "anthropic" else f"{model}/v1", "good", key=KEY)


def trial(at: Place, seconds: float = 20) -> tuple[Trial, list[Question]]:
    asked: list[Question] = []

    async def say(q: Question) -> Answer:
        asked.append(q)
        return await ask_at(at, q, seconds=seconds)

    return Trial(say), asked


# --- the test itself --------------------------------------------------------------


@both
@pytest.mark.parametrize(
    ("name", "level", "found"),
    [
        ("good", "pictures", ("yes", "yes", "yes", "yes", "yes")),
        ("blind", "full", ("yes", "yes", "yes", "yes", "no")),
        # It breaks down over a picture, and is fine again afterwards
        ("chokes", "full", ("yes", "yes", "yes", "yes", "no")),
        ("short", "basic", ("yes", "yes", "yes", "no", None)),
        ("no-tools", "basic", ("yes", "yes", "no", None, None)),
        ("forgetful", "not_enough", ("yes", "no", None, None, None)),
        ("talks", "not_enough", ("no", None, None, None, None)),
        ("hostile", "not_enough", ("no", None, None, None, None)),
    ],
)
async def test_levels(at: Place, name: str, level: str, found: tuple[Any, ...]) -> None:
    t, asked = trial(like(at, name))
    checks = await t.run()
    assert tuple(checks.model_dump().values()) == found
    assert level_of(checks) == level
    # What it cost is known, and nothing is asked that no longer matters
    assert t.read == 100 * len(asked) or name in ("blind", "chokes")
    assert t.written > 0
    assert (found[4] is None) == (not any(p for q in asked for p in _pictures(q)))


def _pictures(q: Question) -> list[Any]:
    return [p for t in q.turns if isinstance(t, Said) for p in t.pictures]


@both
async def test_one_that_is_too_slow_for_long_texts(at: Place) -> None:
    t, _ = trial(like(at, "dozes"), seconds=0.6)
    checks = await t.run()
    assert (checks.shape, checks.memory) == ("yes", "slow")
    assert "Too slow with longer texts" in explain(checks)


@both
@pytest.mark.parametrize(
    ("name", "why"),
    [("refuses", "question"), ("cut-off", "question"), ("nobody", "model"), ("busy", "busy"),
     ("broke", "money"), ("broken", "down"), ("garbage", "odd")],
)  # fmt: skip
async def test_without_an_answer_nothing_is_said_about_it(at: Place, name: str, why: str) -> None:
    t, asked = trial(like(at, name))
    with pytest.raises(ModelError) as e:
        await t.run()
    assert (e.value.why, len(asked)) == (why, 1)


async def test_one_that_goes_down_halfway_is_not_called_unable() -> None:
    asked = 0

    async def say(q: Question) -> Answer:
        nonlocal asked
        asked += 1
        if asked > 1:
            raise ModelError("down")
        return Answer("done", None, "Yes")

    with pytest.raises(ModelError, match="down"):
        await Trial(say).run()


async def test_bad_luck_once_is_forgiven() -> None:
    """The first answer in the right form is as good as one at once."""
    ways = iter(["Yes", "words", "words"])
    tries = 0

    async def say(q: Question) -> Answer:
        nonlocal tries
        if q.shape is None:
            return Answer("done", None, next(ways))
        tries += 1
        if tries == 1:
            return Answer("misshapen", None)
        task = {"title": "Menu", "state": "open", "days_late": 3}
        good = q.shape.model_validate({"summary": "Late", "on_track": False, "tasks": [task]})
        return Answer("done", None, shaped=good)

    checks = await Trial(say).run()
    assert (checks.shape, checks.memory, tries) == ("yes", "no", 2)


def test_the_long_texts_are_as_long_as_we_say() -> None:
    for length, tokens in ((probing._SHORT_TEXT, 16_000), (probing._LONG_TEXT, 64_000)):
        made = long_text(length, "482719")
        assert length <= len(made) < length + 300
        # Even at 3.3 characters to a token there is room for the answer
        assert len(made) / 3.3 + probing._ROOM <= tokens
        # Early, and only there
        assert made.count("482719") == 1
        assert made.index("482719") < 1000


@pytest.mark.parametrize(
    "said", ["482719", "It is 482,719.", "Number 482 719", "The number is 482719, as noted."]
)
def test_a_number_may_be_written_in_ways(said: str) -> None:
    assert probing._says(Answer("done", None, said), "482719")
    assert not probing._says(Answer("done", None, said), "482710")


def test_every_result_can_be_explained() -> None:
    some = ("yes", "no", "slow", None)
    every = [
        Checks(shape=a, memory=b, tools=c, long_memory=d, pictures=e)  # type: ignore[arg-type]
        for a in some for b in some for c in some for d in some for e in some
    ]  # fmt: skip
    assert all(explain(c).endswith(".") for c in every)
    # None of them says that it is good when it is not
    assert not any(explain(c).startswith("Good") for c in every if level_of(c) == "not_enough")


# --- in the worker ------------------------------------------------------------------


def owner(sql: str, **values: Any) -> list[Any]:
    with direct(settings().owner_database_url).begin() as conn:
        # The owner is held to the rules for rows too
        conn.execute(text("ALTER TABLE ai.probe NO FORCE ROW LEVEL SECURITY"))
        done = conn.execute(text(sql), values)
        rows = list(done) if done.returns_rows else []
        conn.execute(text("ALTER TABLE ai.probe FORCE ROW LEVEL SECURITY"))
        return rows


async def work(engine: AsyncEngine, world: World) -> None:
    """Makes every test that waits, also what other tests in this file left behind."""
    while await try_next(engine, world.run):
        pass


async def connect(org: Org, address: str, name: str) -> Any:
    return await add(org, speaks="openai", address=f"{address}/v1", model=name, key=KEY)


async def of(org: Org) -> Any:
    [one] = (await there(org))["items"]
    return one["test"]


async def test_from_adding_a_model_to_knowing_it(
    world: World,
    relay_engine: AsyncEngine,
    model: str,
) -> None:
    org = await on(world, "Forgetful")
    made = await connect(org, model, "forgetful")
    assert made["test"] == {
        "testing": True, "level": None, "tested_at": None, "trouble": None,
        "explanation": "Not tested yet.",
        "checks": dict.fromkeys(["shape", "memory", "tools", "long_memory", "pictures"]),
    }  # fmt: skip
    await work(relay_engine, world)
    now = await of(org)
    assert (now["testing"], now["level"], now["trouble"]) == (False, "not_enough", None)
    assert now["tested_at"]
    assert "forgets the beginning of a longer text" in now["explanation"]
    assert "context length has to be 16,000 tokens or more" in now["explanation"]


async def test_asking_for_a_test(
    world: World,
    relay_engine: AsyncEngine,
    model: str,
) -> None:
    org = await on(world, "Asks")
    made = await connect(org, model, "good")
    path = f"{org.path}/ai/connections/{made['id']}/test"
    await work(relay_engine, world)
    first = await of(org)
    assert first["level"] == "pictures"
    assert first["explanation"] == "Good for everything, also for reading pictures."
    for _ in range(2):
        r = await org.owner.http.post(path)
        assert (r.status_code, r.json()["test"]["testing"]) == (202, True)
        # What it could before still counts
        assert r.json()["test"]["level"] == "pictures"
    assert owner("SELECT count(*) FROM ai.probe WHERE org_id = :o", o=org.id)[0][0] == 2
    assert (await org.member.http.post(path)).status_code == 404
    await switch(org, 1, False)
    r = await org.owner.http.post(path)
    assert (r.status_code, r.json()["code"]) == (409, "ai_off")


async def test_trouble_is_tried_again_and_then_told(
    world: World,
    relay_engine: AsyncEngine,
    model: str,
) -> None:
    org = await on(world, "Troubled")
    await connect(org, model, "busy")
    waits = []
    for _ in range(probing._TRIES):
        assert (await of(org))["testing"] is True
        owner("UPDATE ai.probe SET next_try = now() WHERE org_id = :o", o=org.id)
        await work(relay_engine, world)
        [row] = owner(
            "SELECT extract(epoch FROM next_try - now())::int AS wait, held_until > now() AS held"
            " FROM ai.probe WHERE org_id = :o", o=org.id,
        )  # fmt: skip
        assert not row.held
        waits.append(row.wait)
    # As long as the model itself asked for
    assert all(10 < w <= 17 for w in waits[:2])
    now = await of(org)
    assert (now["testing"], now["level"]) == (False, None)
    assert "too busy" in now["trouble"]


async def test_one_that_never_ends_is_given_up(
    world: World, relay_engine: AsyncEngine, model: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    org = await on(world, "Crashes")
    await connect(org, model, "good")
    begun = 0

    async def crash(*_: Any, **__: Any) -> Answer:
        nonlocal begun
        begun += 1
        raise RuntimeError("as if the worker died")

    monkeypatch.setattr(probing, "ask", crash)
    owner("DELETE FROM ai.probe WHERE org_id <> :o", o=org.id)
    for _ in range(2 * probing._TRIES):
        with pytest.raises(RuntimeError):
            await try_next(relay_engine, world.run)
        # Nobody says any more that they are at it
        owner("UPDATE ai.probe SET held_until = now() - interval '1 s'")
    assert await try_next(relay_engine, world.run) == 1
    assert begun == 2 * probing._TRIES
    now = await of(org)
    assert (now["testing"], now["level"]) == (False, None)
    assert "could not be reached" in now["trouble"]


async def test_a_refused_key_is_told_at_once_and_the_level_stays(
    world: World,
    relay_engine: AsyncEngine,
    model: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    org = await on(world, "Expired")
    made = await connect(org, model, "blind")
    await work(relay_engine, world)
    real = asking.ask_once

    async def expired(at: Place, q: Question, **more: Any) -> Answer:
        return await real(like(at, at.model, key="bad"), q, **more)

    monkeypatch.setattr(asking, "ask_once", expired)
    await org.owner.http.post(f"{org.path}/ai/connections/{made['id']}/test")
    await work(relay_engine, world)
    now = await of(org)
    assert (now["testing"], now["level"]) == (False, "full")
    assert "key was refused" in now["trouble"]
    # The next good one takes the trouble away
    monkeypatch.setattr(asking, "ask_once", real)
    await org.owner.http.post(f"{org.path}/ai/connections/{made['id']}/test")
    await work(relay_engine, world)
    assert (await of(org))["trouble"] is None


async def test_what_is_due(
    world: World,
    relay_engine: AsyncEngine,
    model: str,
) -> None:
    org = await on(world, "Nights")
    await connect(org, model, "good")

    async def due(night: bool) -> list[str]:
        await probing.ask_for_due(relay_engine, world.run, night=night)
        return [
            r.why
            for r in owner(
                "SELECT why FROM ai.probe WHERE org_id = :o AND ended_at IS NULL", o=org.id
            )
        ]

    def age(days: float) -> None:
        owner(
            "UPDATE ai.probe SET ended_at = ended_at - make_interval(secs => :s),"
            " long_at = long_at - make_interval(secs => :s) WHERE org_id = :o",
            s=days * 86400, o=org.id,
        )  # fmt: skip

    def last() -> Any:
        return owner(
            "SELECT * FROM ai.probe WHERE org_id = :o AND ended_at IS NOT NULL"
            " ORDER BY id DESC LIMIT 1", o=org.id,
        )[0]  # fmt: skip

    # One waits already
    assert await due(True) == ["added"]
    await work(relay_engine, world)
    whole = last().tokens_read
    assert await due(True) == []
    age(0.9)
    assert await due(False) == []
    assert await due(True) == ["nightly"]
    await work(relay_engine, world)
    # The long text was read lately, so tonight is cheaper. What it found then still counts
    assert last().tokens_read == whole - 100
    assert (last().level, last().long_memory) == ("pictures", "yes")
    age(7)
    assert await due(True) == ["nightly"]
    await work(relay_engine, world)
    assert last().tokens_read == whole
    # Off: nobody is asked, not even at night. On again: one never tested does not wait for night
    age(1)
    await switch(org, 1, False)
    assert await due(True) == []
    owner("DELETE FROM ai.probe WHERE org_id = :o", o=org.id)
    assert await due(False) == []
    await switch(org, 2, True)
    # Nor of an organization that is shut: nobody in it could switch it off
    for shut in ("suspended", "closing"):
        await identity(
            world, org, "UPDATE identity.organization SET status = :s,"
            " closes_at = now() + interval '9 days' WHERE id = :o", s=shut, o=org.id,
        )  # fmt: skip
        assert await due(True) == []
        assert not await is_on(world.run, org.id)
    await identity(
        world, org, "UPDATE identity.organization SET status = 'active', closes_at = NULL"
        " WHERE id = :o", o=org.id,
    )  # fmt: skip
    assert await due(False) == ["added"]


async def test_off_ends_a_test(
    world: World,
    relay_engine: AsyncEngine,
    model: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(asking, "_LOOK_AGAIN", 0.1)
    org = await on(world, "Halfway")
    await connect(org, model, "silent")
    # Those that others left are gone first
    _stop()
    owner("DELETE FROM ai.probe WHERE org_id <> :o", o=org.id)
    _stop(org)
    going = asyncio.create_task(try_next(relay_engine, world.run))
    await asyncio.sleep(0.5)
    assert not going.done()
    began = time.monotonic()
    await switch(org, 1, False)
    await asyncio.wait_for(going, 5)
    assert time.monotonic() - began < 3
    # It found out nothing, so it leaves nothing. When AI is on again it is due at once
    assert owner("SELECT id FROM ai.probe WHERE org_id = :o", o=org.id) == []


async def test_a_removed_connection_ends_its_call(
    world: World,
    model: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(asking, "_LOOK_AGAIN", 0.1)
    org = await on(world, "Removes")
    made = await connect(org, model, "silent")
    q = Question("You help.", (Said("Hello?"),), 100)
    going = asyncio.create_task(ask(world.run, org.id, UUID(made["id"]), q, feature="try_out"))
    await asyncio.sleep(0.3)
    r = await org.owner.http.delete(f"{org.path}/ai/connections/{made['id']}")
    assert r.status_code == 204, r.text
    with pytest.raises(ModelError, match="gone"):
        await asyncio.wait_for(going, 5)
    assert owner("SELECT id FROM ai.probe WHERE org_id = :o", o=org.id) == []


async def test_one_at_a_time_for_each_organization(
    world: World,
    relay_engine: AsyncEngine,
    model: str,
) -> None:
    org, other = await world.org("Has many"), await world.org("Has one")
    _stop(org, other)
    for o in (org, other):
        await switch(o, 0, True)
    owner("DELETE FROM ai.probe")
    for _ in range(3):
        await connect(org, model, "good")
    await connect(other, model, "good")
    taken = [await probing._take(relay_engine) for _ in range(3)]
    assert [t and t[0] for t in taken] == [org.id, other.id, None]
    # A worker that died in the middle of one: another one takes it later
    owner("UPDATE ai.probe SET held_until = now() - interval '1 s' WHERE org_id = :o", o=other.id)
    again = await probing._take(relay_engine)
    assert again
    assert (again[0], again[3]) == (other.id, 2)
    owner("DELETE FROM ai.probe")


async def test_old_tests_go(
    world: World,
    relay_engine: AsyncEngine,
    model: str,
) -> None:
    org = await on(world, "Old")
    await connect(org, model, "talks")
    await work(relay_engine, world)
    await probing.forget_old(relay_engine)
    assert (await of(org))["level"] == "not_enough"
    owner("UPDATE ai.probe SET ended_at = now() - interval '91 days' WHERE org_id = :o", o=org.id)
    await probing.forget_old(relay_engine)
    assert (await of(org))["explanation"] == "Not tested yet."
