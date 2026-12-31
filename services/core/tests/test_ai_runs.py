"""Requests to AI: each goes on only as long as it may, costs no more than it may, and ends."""

import asyncio
import dataclasses
import json
import sys
import time
from collections.abc import Awaitable, Callable
from datetime import timedelta
from typing import Any
from uuid import UUID, uuid7

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from core.ai import asking, running, usage
from core.ai.facts import WRITING, Fact, Facts, Sentence
from core.ai.features import Scope
from core.ai.happenings import RUN_CHANGED
from core.ai.offer import FEATURES
from core.ai.running import run_next
from core.ai.talk import Answer, Call, ModelError, Place, Question, Results, Said, Tokens
from core.identity.public import acting_for
from core.kit.authz import AuthzUnavailable
from core.kit.config import settings
from core.kit.db import Database, Module
from core.kit.events import Envelope
from core.realtime import RealtimeFeed
from tests.ai_features import TRY_OUT, Note
from tests.test_ai import _stop, _stopped_again, look, switch  # noqa: F401
from tests.test_ai_connections import KEY, add, on
from tests.world import Org, Person, World, audited

type Reply = Callable[[Question, int], Awaitable[Answer]]


@pytest.fixture(autouse=True)
def _open(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(FEATURES, TRY_OUT.name, TRY_OUT)


def owner(sql: str, **values: Any) -> list[Any]:
    """Past the rules for rows, which hold for the owner too."""
    tables = ("run", "step", "usage", "probe", "proposal")
    with create_engine(settings().owner_database_url).begin() as conn:
        for t in tables:
            conn.execute(text(f"ALTER TABLE ai.{t} NO FORCE ROW LEVEL SECURITY"))
        done = conn.execute(text(sql), values)
        rows = list(done) if done.returns_rows else []
        for t in tables:
            conn.execute(text(f"ALTER TABLE ai.{t} FORCE ROW LEVEL SECURITY"))
        return rows


async def identity(world: World, org: Org, sql: str, **values: Any) -> None:
    """Changes something about people that has an effect at the next look."""
    async with world.run.db.transaction(Module.IDENTITY, org_id=org.id) as tx:
        assert await tx.run(sql, **values) > 0


@pytest.fixture(autouse=True)
def _nothing_waits() -> None:
    owner("DELETE FROM ai.run")
    owner("DELETE FROM ai.probe WHERE ended_at IS NULL")


async def ready(world: World, model: str, name: str = "good", level: str = "full") -> Org:
    """An organization that can ask. Its owner leads the project."""
    org = await on(world, f"Asks {name}")
    made = await add(org, speaks="anthropic", address=model, model=name, key=KEY)
    async with world.run.db.transaction(Module.AI, org_id=org.id) as tx:
        await world.found_able(tx, UUID(made["id"]), level)
    return org


async def ask_ai(org: Org, want: int = 202, who: Person | None = None, **more: Any) -> Any:
    body = {"feature": "try_out", "project_id": org.project["id"]} | more
    r = await (who or org.owner).http.post(f"{org.path}/ai/runs", json=body)
    assert r.status_code == want, r.text
    return r.json()


async def of(org: Org, run: Any, want: int = 200, who: Person | None = None) -> Any:
    r = await (who or org.owner).http.get(f"{org.path}/ai/runs/{run['id']}")
    assert r.status_code == want, r.text
    return r.json()


async def ended(org: Org, run: Any) -> tuple[str, str | None]:
    now = await of(org, run)
    assert (now["ended_at"] is None) == (now["state"] in ("waiting", "running"))
    return now["state"], now["why"]


def steps(run: Any) -> list[tuple[str, Any]]:
    rows = owner("SELECT kind, data FROM ai.step WHERE run_id = :r ORDER BY n", r=run["id"])
    return [(r.kind, r.data) for r in rows]


def used(org: Org, feature: str = "try_out") -> tuple[int, int, int]:
    found = owner(
        "SELECT calls, read, written FROM ai.usage WHERE org_id = :o AND feature = :f",
        o=org.id, f=feature,
    )  # fmt: skip
    return tuple(found[0]) if found else (0, 0, 0)


@pytest.fixture
def replies(monkeypatch: pytest.MonkeyPatch) -> Callable[[Reply], list[Question]]:
    """A model that says what the test wants. It gets the question and how many came before."""

    def use(reply: Reply) -> list[Question]:
        asked: list[Question] = []

        async def ask_at(at: Place, q: Question, *, seconds: float = 600) -> Answer:
            asked.append(q)
            return await reply(q, len(asked) - 1)

        monkeypatch.setattr(asking, "ask_at", ask_at)
        return asked

    return use


FINE = Note(title=Sentence(text="It goes on.", sources=["F1"]), more=[])
GOOD = Answer("done", Tokens(10, 5), "{}", shaped=FINE, turn={})


def looks(*calls: tuple[str, Any]) -> Answer:
    made = tuple(Call(f"c{n}", name, args) for n, (name, args) in enumerate(calls))
    return Answer("tools", Tokens(10, 5), calls=made, turn={"role": "assistant"})


# --- from asking to the end -------------------------------------------------------


async def test_a_request(world: World, relay_engine: AsyncEngine, model: str) -> None:
    org = await ready(world, model)
    asked = await ask_ai(org)
    assert (asked["state"], asked["why"], asked["ended_at"]) == ("waiting", None, None)
    # Pressed twice
    assert (await ask_ai(org))["id"] == asked["id"]
    assert await run_next(relay_engine, world.run) == 1
    assert await ended(org, asked) == ("done", None)
    assert await run_next(relay_engine, world.run) == 0
    said, first, found, second = steps(asked)
    named = '[F1] The name of the project is {F1.name}="Website".'
    assert said[0] == "said"
    assert said[1]["rules"] == f"You write one note.\n\n{WRITING}"
    assert said[1]["text"] == f"Write a note about this project.\n\n{named}"
    assert first[0] == "answered"
    assert first[1]["calls"] == [{"name": "look", "arguments": {"what": "name"}}]
    # The same fact keeps its id
    assert found == ("looked_up", {"found": [{"text": named, "failed": False}], "facts": {}})
    assert (second[0], second[1]["ended"]) == ("answered", "done")
    # What it cost stands at the request and in the month, and is the same
    [row] = owner("SELECT * FROM ai.run WHERE id = :r", r=asked["id"])
    assert (row.tokens_read, row.lookups, row.tries) == (200, 1, 1)
    assert used(org) == (2, row.tokens_read, row.tokens_written)
    # The next one is a new one
    assert (await ask_ai(org))["id"] != asked["id"]


async def test_who_may_ask_and_look(world: World, model: str) -> None:
    org = await ready(world, model)
    lead = await world.join(org, project_role="lead")
    # On the project, but not leading it. Not on it. A client
    await ask_ai(org, 403, org.viewer)
    guest = await world.join(org, "guest", "client")
    await ask_ai(org, 404, guest)
    assert (await ask_ai(org, 422, feature="rule_the_world"))["code"] == "ai_no_such_feature"
    asked = await ask_ai(org)
    # Someone else who leads it asks for themself
    other = await ask_ai(org, who=lead)
    assert other["id"] != asked["id"]
    await of(org, asked, 404, lead)
    r = await lead.http.post(f"{org.path}/ai/runs/{asked['id']}/stop")
    assert r.status_code == 404


async def test_what_is_needed_to_ask(world: World, model: str) -> None:
    org = await on(world, "Lacks")
    assert (await ask_ai(org, 409))["code"] == "ai_no_model"
    org = await ready(world, model, level="basic")
    assert (await ask_ai(org, 409))["code"] == "ai_no_model"
    org = await ready(world, model)
    version = (await look(org))["version"]
    r = await org.owner.http.patch(
        f"{org.path}/ai/setting",
        json={"monthly_limit": 0}, headers={"If-Match": f'"{version}"'},
    )  # fmt: skip
    assert r.status_code == 200, r.text
    assert (await ask_ai(org, 409))["code"] == "ai_limit"
    await switch(org, version + 1, False)
    assert (await ask_ai(org, 409))["code"] == "ai_off"


async def _outbox(relay: AsyncEngine, org: Org) -> Any:
    async with relay.connect() as conn:
        found = await conn.execute(
            text("SELECT payload FROM events.outbox WHERE org_id = :o ORDER BY id"), {"o": org.id}
        )
        return found.all()


async def test_only_their_own_screens_hear_of_it(
    world: World, db: Database, relay_engine: AsyncEngine, model: str
) -> None:
    org = await ready(world, model)
    asked = await ask_ai(org)
    await run_next(relay_engine, world.run)
    [payload] = [
        r.payload for r in await _outbox(relay_engine, org) if r.payload["type"] == RUN_CHANGED.name
    ]
    assert payload["subject"] == asked["id"]
    assert payload["data"] == {"version": 1, "changed": [], "people": [str(org.owner.id)]}
    sent: list[tuple[str, dict[str, Any]]] = []

    class Bus:
        async def publish(self, channel: str, message: str) -> None:
            sent.append((channel, json.loads(message)))

    feed = RealtimeFeed(relay_engine, db)
    feed.bus = Bus()  # type: ignore[assignment]
    event = {
        **payload, "id": uuid7(), "time": "2026-12-31T00:00:00Z", "partitionkey": str(org.id),
        "sequence": 5, "orgid": org.id,
    }  # fmt: skip
    async with db.transaction(Module.PLATFORM, org_id=org.id) as tx:
        await feed.handle(tx, Envelope.model_validate(event))
    [(channel, message)] = sent
    assert channel == f"mine:{org.id}:{org.owner.id}"
    assert (message["type"], message["subject"]) == ("ai.run.changed", asked["id"])
    assert "people" not in message


# --- it goes on only as long as it may ----------------------------------------------


async def _switch_off(world: World, org: Org) -> None:
    await switch(org, (await look(org))["version"], False)


async def _platform_stop(world: World, org: Org) -> None:
    _stop()


async def _leaves(world: World, org: Org) -> None:
    lead = world.asker  # type: ignore[attr-defined]
    r = await org.owner.http.delete(f"{org.path}/members/{lead.id}")
    assert r.status_code == 204, r.text


async def _no_lead(world: World, org: Org) -> None:
    lead = world.asker  # type: ignore[attr-defined]
    path = f"{org.path}/projects/{org.project['id']}/members/{lead.id}"
    r = await org.owner.http.delete(path)
    assert r.status_code == 204, r.text


async def _suspended(world: World, org: Org) -> None:
    await identity(
        world, org, "UPDATE identity.organization SET status = 'suspended' WHERE id = :o", o=org.id
    )


async def _asks_for_two(world: World, org: Org) -> None:
    lead = world.asker  # type: ignore[attr-defined]
    await identity(
        world,
        org,
        "DELETE FROM identity.credential WHERE user_id = :u AND kind = 'totp'",
        u=lead.id,
    )
    await identity(
        world,
        org,
        "UPDATE identity.organization SET require_second_factor = true WHERE id = :o",
        o=org.id,
    )


async def _connection_goes(world: World, org: Org) -> None:
    [one] = (await org.owner.http.get(f"{org.path}/ai/connections")).json()["items"]
    r = await org.owner.http.delete(f"{org.path}/ai/connections/{one['id']}")
    assert r.status_code == 204, r.text


ENDS = {
    "the switch": (_switch_off, "off", "off"),
    "our stop": (_platform_stop, "off", "off"),
    "left the organization": (_leaves, "no_access", "no_access"),
    "no longer leads": (_no_lead, "no_access", "no_access"),
    "suspended": (_suspended, "no_access", "no_access"),
    "second factor": (_asks_for_two, "no_access", "no_access"),
    "connection": (_connection_goes, "gone", "no_model"),
}


@pytest.fixture
def quick(monkeypatch: pytest.MonkeyPatch) -> None:
    """Everything that looks again does so more often. What it looks at is the same."""
    monkeypatch.setattr(asking, "_LOOK_AGAIN", 0.1)
    monkeypatch.setattr(running, "_LOOK_AGAIN", 0.1)


def test_looking_again_is_often_enough() -> None:
    """Within a minute, with the time that one look may take."""
    assert running._LOOK_AGAIN <= 10
    assert asking._LOOK_AGAIN <= 10
    assert 3 * running._LOOK_AGAIN <= running._HELD <= 45


async def _state(asked: Any) -> Any:
    return owner("SELECT * FROM ai.run WHERE id = :r", r=asked["id"])[0]


@pytest.mark.parametrize("name", ENDS)
async def test_what_ends_a_request(
    world: World, relay_engine: AsyncEngine, model: str, quick: None, name: str
) -> None:
    """The model thinks and thinks. Only we can end it."""
    happens, why, _ = ENDS[name]
    org = await ready(world, model, "silent")
    lead = world.asker = await world.join(org, project_role="lead")  # type: ignore[attr-defined]
    asked = await ask_ai(org, who=lead)
    going = asyncio.create_task(run_next(relay_engine, world.run))
    await asyncio.sleep(0.6)
    assert not going.done()
    assert (await of(org, asked, who=lead))["state"] == "running"
    await happens(world, org)
    async with asyncio.timeout(10):
        await going
    now = await _state(asked)
    assert (now.how, now.why) == ("failed", why)
    # What it may have cost still counts: nobody can know better
    assert used(org)[0] == 1
    assert used(org)[2] == TRY_OUT.answer_tokens


@pytest.mark.parametrize("name", ENDS)
async def test_what_waited_is_checked_again(
    world: World, relay_engine: AsyncEngine, model: str, name: str
) -> None:
    happens, _, why = ENDS[name]
    org = await ready(world, model)
    lead = world.asker = await world.join(org, project_role="lead")  # type: ignore[attr-defined]
    asked = await ask_ai(org, who=lead)
    await happens(world, org)
    await run_next(relay_engine, world.run)
    now = await _state(asked)
    assert (now.how, now.why) == ("failed", why)
    # Nothing was read for it, and no model was asked
    assert steps(asked) == []
    assert used(org) == (0, 0, 0)


async def test_stopping_it(
    world: World, relay_engine: AsyncEngine, model: str, quick: None
) -> None:
    org = await ready(world, model, "silent")
    asked = await ask_ai(org)
    going = asyncio.create_task(run_next(relay_engine, world.run))
    await asyncio.sleep(0.5)
    r = await org.owner.http.post(f"{org.path}/ai/runs/{asked['id']}/stop")
    assert (r.status_code, r.json()["state"]) == (200, "stopped")
    # At once a new one can be asked for
    again = await ask_ai(org)
    assert again["id"] != asked["id"]
    await asyncio.wait_for(going, 5)
    assert await ended(org, asked) == ("stopped", None)
    # One that never began, also while AI is off. Again changes nothing
    await _switch_off(world, org)
    for _ in range(2):
        r = await org.owner.http.post(f"{org.path}/ai/runs/{again['id']}/stop")
        assert (r.status_code, r.json()["state"]) == (200, "stopped")


async def test_deleting_the_records(
    world: World, relay_engine: AsyncEngine, model: str, quick: None
) -> None:
    org = await ready(world, model)
    old = await ask_ai(org)
    await run_next(relay_engine, world.run)
    before = used(org)
    r = await org.member.http.delete(f"{org.path}/ai/records")
    assert r.status_code == 404
    waiting = await ask_ai(org)
    r = await org.owner.http.delete(f"{org.path}/ai/records")
    assert r.status_code == 204, r.text
    for run in (old, waiting):
        await of(org, run, 404)
        assert steps(run) == []
    # Else the limit could be passed this way
    assert used(org) == before
    assert "ai.records_deleted" in [action for action, _ in await audited(world, org)]


async def test_permissions_that_cannot_be_checked(
    world: World, relay_engine: AsyncEngine, model: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Not a no, and not a yes either."""
    org = await ready(world, model)
    asked = await ask_ai(org)
    good = TRY_OUT.may

    async def down(*_: Any) -> None:
        raise AuthzUnavailable

    monkeypatch.setitem(FEATURES, "try_out", dataclasses.replace(TRY_OUT, may=down))
    await run_next(relay_engine, world.run)
    assert await ended(org, asked) == ("waiting", None)
    assert used(org) == (0, 0, 0)
    monkeypatch.setitem(FEATURES, "try_out", dataclasses.replace(TRY_OUT, may=good))
    owner("UPDATE ai.run SET next_try = now()")
    await run_next(relay_engine, world.run)
    assert await ended(org, asked) == ("done", None)


async def test_acting_for_someone(world: World) -> None:
    org = await world.org("Acts")
    now = await acting_for(world.run, org.id, org.owner.id)
    assert now
    assert (now.role, now.user_id, now.org_id) == ("owner", org.owner.id, org.id)
    guest = await world.join(org, "guest", "client")
    for who in (guest.id, world.b.owner.id, uuid7()):
        assert await acting_for(world.run, org.id, who) is None
    # Asked for two factors: someone who has them, and someone without
    await identity(
        world,
        org,
        "UPDATE identity.organization SET require_second_factor = true WHERE id = :o",
        o=org.id,
    )
    assert await acting_for(world.run, org.id, org.member.id)
    await identity(
        world,
        org,
        "DELETE FROM identity.credential WHERE user_id = :u AND kind = 'totp'",
        u=org.member.id,
    )
    assert await acting_for(world.run, org.id, org.member.id) is None
    # Must come through the organization's own system, and has not. Owners need not
    await identity(world, org, 
        "UPDATE identity.organization SET require_second_factor = false, require_sso = true,"
        " sso_since = now() WHERE id = :o", o=org.id,
    )  # fmt: skip
    assert await acting_for(world.run, org.id, org.member.id) is None
    assert await acting_for(world.run, org.id, org.owner.id)
    await identity(
        world, org, "UPDATE identity.organization SET require_sso = false WHERE id = :o", o=org.id
    )
    await identity(world, org, 
        "UPDATE identity.membership SET locked_at = now() WHERE org_id = :o AND user_id = :u",
        o=org.id, u=org.owner.id,
    )  # fmt: skip
    assert await acting_for(world.run, org.id, org.owner.id) is None


# --- it costs no more than it may -----------------------------------------------------


async def limit(org: Org, most: int) -> Any:
    now = await look(org)
    r = await org.owner.http.patch(
        f"{org.path}/ai/setting",
        json={"monthly_limit": most}, headers={"If-Match": f'"{now["version"]}"'},
    )  # fmt: skip
    assert r.status_code == 200, r.text
    return r.json()


async def test_setting_the_limit(world: World) -> None:
    org = await on(world, "Limits")
    assert (await look(org))["monthly_limit"] == 5_000_000
    now = await limit(org, 7000)
    # The switch stays, and the other way round
    assert (now["on"], now["monthly_limit"], now["version"]) == (True, 7000, 2)
    assert (await switch(org, 2, False))["monthly_limit"] == 7000
    r = await org.owner.http.patch(
        f"{org.path}/ai/setting", json={"monthly_limit": -1}, headers={"If-Match": '"3"'}
    )
    assert r.status_code == 422
    [told] = [e for action, e in await audited(world, org) if action == "ai.limit_changed"]
    assert told["data"]["detail"] == {"old": "5000000", "new": "7000"}


async def test_the_limit_ends_a_request(
    world: World, relay_engine: AsyncEngine, replies: Any, model: str
) -> None:
    org = await ready(world, model)

    async def reply(q: Question, n: int) -> Answer:
        # The first one uses nearly all there is
        return dataclasses.replace(looks(("look", {"what": "code"})), tokens=Tokens(4000, 500))

    asked_of_it = replies(reply)
    await limit(org, 5000)
    asked = await ask_ai(org)
    await run_next(relay_engine, world.run)
    assert await ended(org, asked) == ("failed", "limit")
    assert (len(asked_of_it), used(org)) == (1, (1, 4000, 500))
    # Not even one question fits any more, but something is left
    asked = await ask_ai(org)
    await run_next(relay_engine, world.run)
    assert (await ended(org, asked), len(asked_of_it)) == (("failed", "limit"), 1)
    # More room, and it goes on. A new month would do the same
    await limit(org, 50_000)
    owner("UPDATE ai.usage SET month = month - interval '1 month' WHERE org_id = :o", o=org.id)
    await ask_ai(org)
    await run_next(relay_engine, world.run)
    assert len(asked_of_it) > 1
    r = await org.owner.http.get(f"{org.path}/ai/usage")
    shown = r.json()
    assert shown["monthly_limit"] == 50_000
    assert [m["total"] for m in shown["months"]][1] == 4500
    assert shown["months"][1]["features"] == [
        {"feature": "try_out", "calls": 1, "read": 4000, "written": 500}
    ]
    assert (await org.member.http.get(f"{org.path}/ai/usage")).status_code == 404


async def test_many_at_once_cannot_pass_it_together(world: World) -> None:
    org = await on(world, "Crowd")
    await limit(org, 1000)
    booked = await asyncio.gather(
        *(usage.book(world.run, org.id, "try_out", Tokens(200, 100)) for _ in range(8))
    )
    assert sum(b is not None for b in booked) == 3
    # One of them turned out smaller, so there is room again
    first = next(b for b in booked if b)
    await usage.settle(world.run, org.id, first, Tokens(10, 5))
    assert await usage.book(world.run, org.id, "try_out", Tokens(200, 100))
    assert used(org) == (4, 610, 305)


@pytest.mark.parametrize(
    ("why", "counts"), [("busy", False), ("key", False), ("slow", True), ("odd", True)]
)
async def test_what_a_failed_call_counts(
    world: World, replies: Any, model: str, why: Any, counts: bool
) -> None:
    org = await ready(world, model)

    async def fails(q: Question, n: int) -> Answer:
        raise ModelError(why)

    replies(fails)
    [one] = (await org.owner.http.get(f"{org.path}/ai/connections")).json()["items"]
    q = Question("You help.", (Said("Hello"),), 100)
    with pytest.raises(ModelError):
        await asking.ask(world.run, org.id, UUID(one["id"]), q, feature="try_out")
    assert used(org) == ((1, usage.at_most(q).read, 100) if counts else (1, 0, 0))


async def test_a_model_that_does_not_say_what_it_used(
    world: World, relay_engine: AsyncEngine, replies: Any, model: str
) -> None:
    org = await ready(world, model)

    async def silent_about_it(q: Question, n: int) -> Answer:
        return dataclasses.replace(GOOD, tokens=None)

    q = replies(silent_about_it)
    asked = await ask_ai(org)
    await run_next(relay_engine, world.run)
    assert await ended(org, asked) == ("done", None)
    most = usage.at_most(q[0])
    assert used(org) == (1, most.read, 1000)
    # Never less than there can have been
    assert most.read > (len(q[0].rules) + len(q[0].turns[0].text)) // 4  # type: ignore[union-attr]


async def test_tests_of_models_count_too(
    world: World, relay_engine: AsyncEngine, model: str
) -> None:
    from core.ai import probing

    org = await on(world, "Tests count")
    made = await add(org, speaks="anthropic", address=model, model="forgetful", key=KEY)
    while await probing.try_next(relay_engine, world.run):
        pass
    calls, read, _ = used(org, "model_test")
    assert calls > 1
    assert read == 100 * calls
    # Used up: it says so, and what was found before stays
    await limit(org, 100)
    r = await org.owner.http.post(f"{org.path}/ai/connections/{made['id']}/test")
    assert r.status_code == 202
    await probing.try_next(relay_engine, world.run)
    [now] = (await org.owner.http.get(f"{org.path}/ai/connections")).json()["items"]
    assert now["test"]["level"] == "not_enough"
    assert "monthly limit" in now["test"]["trouble"]
    assert used(org, "model_test")[0] == calls


# --- what the model does --------------------------------------------------------------


async def test_too_many_look_ups(
    world: World, relay_engine: AsyncEngine, replies: Any, model: str
) -> None:
    org = await ready(world, model)

    async def again(q: Question, n: int) -> Answer:
        return looks(*[("look", {"what": "code"})] * 5)

    asked_of_it = replies(again)
    asked = await ask_ai(org)
    await run_next(relay_engine, world.run)
    assert await ended(org, asked) == ("failed", "too_much")
    found = [r["text"] for kind, d in steps(asked) if kind == "looked_up" for r in d["found"]]
    assert found[:12] == ['[F2] The code of the project is {F2.code}="WEB".'] * 12
    # It was told, and had one more chance to answer
    assert found[12:] == ["There are no more look-ups. Answer with what you have."] * 3
    assert len(asked_of_it) == 4


async def test_a_request_has_a_limit_of_its_own(
    world: World, relay_engine: AsyncEngine, replies: Any, model: str
) -> None:
    org = await ready(world, model)

    async def much(q: Question, n: int) -> Answer:
        return dataclasses.replace(looks(("look", {"what": "code"})), tokens=Tokens(30_000, 500))

    asked_of_it = replies(much)
    asked = await ask_ai(org)
    await run_next(relay_engine, world.run)
    assert (await ended(org, asked), len(asked_of_it)) == (("failed", "too_much"), 2)


async def test_answers_that_cannot_be_used(
    world: World, relay_engine: AsyncEngine, replies: Any, model: str
) -> None:
    org = await ready(world, model)

    async def bad(q: Question, n: int) -> Answer:
        return Answer(("misshapen", "cut_off", "refused")[n % 3], Tokens(10, 5))  # type: ignore[arg-type]

    asked_of_it = replies(bad)
    asked = await ask_ai(org)
    await run_next(relay_engine, world.run)
    assert (await ended(org, asked), len(asked_of_it)) == (("failed", "no_answer"), 3)

    async def at_last(q: Question, n: int) -> Answer:
        return GOOD if n == 2 else await bad(q, n)

    replies(at_last)
    asked = await ask_ai(org)
    await run_next(relay_engine, world.run)
    assert await ended(org, asked) == ("done", None)


async def test_a_busy_model_gets_time_and_a_wrong_key_does_not(
    world: World, relay_engine: AsyncEngine, replies: Any, model: str
) -> None:
    org = await ready(world, model)

    async def busy(q: Question, n: int) -> Answer:
        if n == 0:
            raise ModelError("busy", status=429, wait=0)
        return GOOD

    replies(busy)
    asked = await ask_ai(org)
    await run_next(relay_engine, world.run)
    assert await ended(org, asked) == ("done", None)
    assert steps(asked)[1] == ("failed", {"why": "busy", "status": 429})

    async def much_later(q: Question, n: int) -> Answer:
        raise ModelError("busy", wait=600)

    async def wrong_key(q: Question, n: int) -> Answer:
        raise ModelError("key", status=401)

    for reply, why in ((much_later, "busy"), (wrong_key, "key")):
        asked_of_it = replies(reply)
        asked = await ask_ai(org)
        began = time.monotonic()
        await run_next(relay_engine, world.run)
        assert (await ended(org, asked), len(asked_of_it)) == (("failed", why), 1)
        assert time.monotonic() - began < 3


async def test_a_model_that_never_answers(
    world: World, relay_engine: AsyncEngine, model: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    org = await ready(world, model, "silent")
    monkeypatch.setattr(running, "_SECONDS", 1.0)
    asked = await ask_ai(org)
    await run_next(relay_engine, world.run)
    assert await ended(org, asked) == ("failed", "slow")


async def test_the_model_cannot_look_further_than_the_project(
    world: World, relay_engine: AsyncEngine, replies: Any, model: str
) -> None:
    org = await ready(world, model)
    r = await org.owner.http.post(f"{org.path}/projects", json={"name": "Secret", "code": "SEC"})
    r = await org.owner.http.post(
        f"{org.path}/tasks", json={"project_id": r.json()["id"], "title": "Secret task"}
    )
    other = r.json()["id"]

    async def curious(q: Question, n: int) -> Answer:
        if n:
            return GOOD
        return looks(
            ("read_task", {"id": org.task["id"]}),
            # Another project of the same person, another organization, nothing at all
            ("read_task", {"id": other}),
            ("read_task", {"id": world.b.task["id"]}),
            ("read_task", {"id": str(uuid7())}),
            # Wider than it was given
            ("read_task", {"id": other, "project_id": other}),
            ("read_task", {}),
            ("delete_task", {"id": org.task["id"]}),
        )

    asked_of_it = replies(curious)
    asked = await ask_ai(org)
    await run_next(relay_engine, world.run)
    assert await ended(org, asked) == ("done", None)
    told = asked_of_it[1].turns[-1]
    assert isinstance(told, Results)
    assert [(r.text, r.failed) for r in told.of] == [
        ('[F2] There is a task {F2.title}="First", number {F2.number}="1".', False),
        *[("Nothing found.", True)] * 4,
        ("The tool does not take these arguments.", True),
        ("There is no such tool.", True),
    ]


async def test_what_the_database_cannot_hold(
    world: World, relay_engine: AsyncEngine, replies: Any, model: str
) -> None:
    org = await ready(world, model)

    async def odd(q: Question, n: int) -> Answer:
        if n:
            return dataclasses.replace(GOOD, text="a\0b \ud800 \\u0000")
        return looks(("look\0", {"wh\0at": ["\ud800"]}))

    replies(odd)
    asked = await ask_ai(org)
    await run_next(relay_engine, world.run)
    assert await ended(org, asked) == ("done", None)
    assert steps(asked)[-1][1]["text"] == "ab ? \\u0000"


async def test_a_long_find_is_cut(world: World, model: str) -> None:
    async def long(scope: Scope, wanted: Any) -> list[Fact]:
        return [
            Fact(kind="task", of=uuid7(), says="{it}.", values={"it": f"{n}{'x' * 3000}"})
            for n in range(20)
        ]

    first = dataclasses.replace(TRY_OUT.lookups[0], find=long)
    f = dataclasses.replace(TRY_OUT, lookups=(first,))
    call = Call("c", "look", {"what": "name"})
    found = await running._find(f, None, Facts(), call)  # type: ignore[arg-type]
    assert len(found.text) < 20_100
    assert found.text.endswith("(The rest is left out.)")


# --- workers that die, and taking turns -------------------------------------------------


async def _worker() -> asyncio.subprocess.Process:
    return await asyncio.create_subprocess_exec(sys.executable, "-m", "tests.ai_features")


async def _until(asked: Any, is_so: Callable[[Any], bool]) -> Any:
    async with asyncio.timeout(40):
        while not is_so(now := await _state(asked)):  # noqa: ASYNC110
            await asyncio.sleep(0.1)
    return now


async def test_it_survives_a_killed_worker(world: World, model: str) -> None:
    org = await ready(world, model, "slow")
    asked = await ask_ai(org)
    first = await _worker()
    try:
        # In the middle of a question
        await _until(asked, lambda r: used(org)[0] == 1)
    finally:
        first.kill()
        await first.wait()
    assert (await of(org, asked))["state"] == "running"
    # As if the time had passed after which its silence is noticed
    owner("UPDATE ai.run SET held_until = now() - interval '1 s'")
    second = await _worker()
    try:
        now = await _until(asked, lambda r: r.ended_at is not None)
        assert (now.how, now.tries) == ("done", 2)
        # The question that nobody heard the answer to counts as well
        calls, read, _ = used(org)
        assert calls == 3
        assert read > now.tokens_read
        # Told to stop, as for an update: the next one need not wait, and no try is lost
        again = await ask_ai(org)
        await _until(again, lambda r: used(org)[0] == 4)
        second.terminate()
        assert await second.wait() == 0
        left = await _state(again)
        assert (left.held_until, left.tries, left.ended_at) == (None, 0, None)
    finally:
        if second.returncode is None:
            second.kill()


async def test_one_that_kills_every_worker_is_given_up(
    world: World, relay_engine: AsyncEngine, model: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    org = await ready(world, model)
    asked = await ask_ai(org)
    for n in range(running._TRIES):
        taken = await running._take(relay_engine)
        assert taken
        assert taken[2] == n + 1
        assert await running._take(relay_engine) is None
        owner("UPDATE ai.run SET held_until = now() - interval '1 s'")
    await run_next(relay_engine, world.run)
    assert await ended(org, asked) == ("failed", "crashed")

    # The same for one that fails at our end
    async def breaks(scope: Scope) -> Any:
        raise RuntimeError("a mistake of ours")

    monkeypatch.setitem(FEATURES, "try_out", dataclasses.replace(TRY_OUT, prepare=breaks))
    asked = await ask_ai(org)
    for _ in range(running._TRIES):
        assert (await ended(org, asked))[0] == "waiting"
        await run_next(relay_engine, world.run)
        owner("UPDATE ai.run SET next_try = now() WHERE ended_at IS NULL")
    assert await ended(org, asked) == ("failed", "crashed")


async def test_a_worker_that_was_only_slow_writes_nothing_more(
    world: World, relay_engine: AsyncEngine, replies: Any, model: str
) -> None:
    """It hung so long that another one took over. Then it wakes up."""
    org = await ready(world, model)
    asked = await ask_ai(org)

    async def meanwhile(q: Question, n: int) -> Answer:
        if n == 0:
            owner("UPDATE ai.run SET held_until = now() - interval '1 s'")
            assert await running._take(relay_engine)
        return GOOD

    replies(meanwhile)
    await run_next(relay_engine, world.run)
    now = await _state(asked)
    assert (now.ended_at, now.tries, now.tokens_read) == (None, 2, 0)
    assert [kind for kind, _ in steps(asked)] == ["said"]


async def test_nobody_waits_for_it_any_more(
    world: World, relay_engine: AsyncEngine, model: str
) -> None:
    org = await ready(world, model)
    asked = await ask_ai(org)
    owner("UPDATE ai.run SET asked_at = now() - interval '11 minutes'")
    await run_next(relay_engine, world.run)
    assert await ended(org, asked) == ("failed", "late")
    assert used(org) == (0, 0, 0)


async def test_turns_are_fair(world: World, relay_engine: AsyncEngine, model: str) -> None:
    busy, other = await ready(world, model), await ready(world, model, "blind")
    _stop(busy, other)
    leads = [await world.join(busy, project_role="lead") for _ in range(3)]
    for who in leads:
        await ask_ai(busy, who=who)
    await ask_ai(other)
    # All at the same moment
    taken = [t for t in await asyncio.gather(*(running._take(relay_engine) for _ in range(4))) if t]
    assert sorted(str(t[0]) for t in taken) == sorted(map(str, [busy.id, busy.id, other.id]))
    # The other one did not wait for the second of the busy one
    first = await asyncio.to_thread(
        owner, "SELECT org_id FROM ai.run WHERE held_until IS NULL AND ended_at IS NULL"
    )
    assert [r.org_id for r in first] == [busy.id]


@pytest.mark.parametrize("planner", ["as usual", "in a loop"])
async def test_only_one_is_taken_however_the_database_goes_about_it(
    world: World, model: str, planner: str
) -> None:
    """It may look for the next one again for each row that it compares, and find another."""
    org = await ready(world, model)
    for n in range(3):
        lead = await world.join(org, project_role="lead")
        assert await ask_ai(org, who=lead), n
    ways = "hashjoin mergejoin hashagg sort material memoize indexscan indexonlyscan bitmapscan"
    options = " ".join(f"-c enable_{way}=off" for way in ways.split())
    loops = create_async_engine(
        settings().relay_database_url,
        connect_args={"options": options} if planner == "in a loop" else {},
    )
    try:
        for n in range(1, running._AT_ONCE + 1):
            assert await running._take(loops)
            [row] = owner("SELECT count(*) AS n FROM ai.run WHERE held_until IS NOT NULL")
            assert row.n == n
        assert await running._take(loops) is None
    finally:
        await loops.dispose()


# --- which model, and what is forgotten ---------------------------------------------------


async def test_choosing_the_model(world: World, model: str) -> None:
    org = await on(world, "Chooses")

    async def there() -> dict[str, bool]:
        r = await org.owner.http.get(f"{org.path}/ai/connections")
        return {c["model"]: c["used"] for c in r.json()["items"]}

    made = {
        name: await add(org, speaks="anthropic", address=model, model=name, key=KEY)
        for name in ("good", "blind")
    }
    assert await there() == {"good": True, "blind": False}
    path = f"{org.path}/ai/connections"
    assert (await org.member.http.post(f"{path}/{made['blind']['id']}/use")).status_code == 404
    r = await org.owner.http.post(f"{path}/{made['blind']['id']}/use")
    assert (r.status_code, r.json()["used"]) == (200, True)
    assert await there() == {"good": False, "blind": True}
    # The one that is left belongs to someone else perhaps, so it does not take over by itself
    await org.owner.http.delete(f"{path}/{made['blind']['id']}")
    assert await there() == {"good": False}
    assert (await ask_ai(org, 409))["code"] == "ai_no_model"
    assert "ai.model_chosen" in [action for action, _ in await audited(world, org)]


async def test_after_thirty_days_only_counts_are_left(
    world: World, relay_engine: AsyncEngine, model: str
) -> None:
    org = await ready(world, model)
    old, new = await ask_ai(org), None
    await run_next(relay_engine, world.run)
    new = await ask_ai(org)
    await run_next(relay_engine, world.run)
    owner(
        "UPDATE ai.run SET ended_at = now() - :age WHERE id = :r",
        r=old["id"], age=timedelta(days=30, seconds=1),
    )  # fmt: skip
    r = await org.owner.http.get("/v1/me/copy")
    [mine] = [o for o in r.json()["organizations"] if o["id"] == str(org.id)]
    assert len(mine["asked_of_ai"]) == 2
    assert await running.forget_old(relay_engine) == 1
    assert await running.forget_old(relay_engine) == 0
    gone = await _state(old)
    assert (gone.asker_id, gone.how, gone.tokens_read) == (None, "done", 200)
    assert steps(old) == []
    assert steps(new)
    await of(org, old, 404)
    await of(org, new)
