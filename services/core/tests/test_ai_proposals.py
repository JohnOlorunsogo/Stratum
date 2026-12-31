"""What AI proposes: checked, kept with its sources, and nothing until a person takes it."""

import asyncio
import dataclasses
from datetime import date
from itertools import pairwise
from typing import Any
from uuid import UUID, uuid7

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from core.ai import proposals, running, setting
from core.ai.facts import Facts, Sentence
from core.ai.happenings import RUN_CHANGED
from core.ai.offer import FEATURES
from core.ai.running import run_next
from core.ai.talk import Answer, Question, Said, Tokens
from core.identity.public import acting_for
from core.kit.db import Module
from tests.ai_features import TRY_OUT, Note
from tests.test_ai import _stop, _stopped_again, look, switch  # noqa: F401
from tests.test_ai_connections import KEY, add, on
from tests.test_ai_runs import (  # noqa: F401
    FINE,
    GOOD,
    _nothing_waits,
    _open,
    _outbox,
    ask_ai,
    ended,
    looks,
    of,
    owner,
    quick,
    ready,
    replies,
    steps,
    used,
)
from tests.world import Org, Person, World


def wrote(*sentences: tuple[str, list[str]]) -> Answer:
    title, *more = [Sentence(text=text, sources=sources) for text, sources in sentences]
    note = Note(title=title, more=more)
    return Answer("done", Tokens(10, 5), "{}", shaped=note, turn={"role": "assistant"})


async def proposal(org: Org, id: str, want: int = 200, who: Person | None = None) -> Any:
    r = await (who or org.owner).http.get(f"{org.path}/ai/proposals/{id}")
    assert r.status_code == want, r.text
    return r.json()


async def act(
    org: Org, id: str, what: str, want: int, who: Person | None = None, **body: Any
) -> Any:
    r = await (who or org.owner).http.post(
        f"{org.path}/ai/proposals/{id}/{what}", json=body if what == "refuse" else None
    )
    assert r.status_code == want, r.text
    return r.json() if r.content else None


async def proposed(
    world: World, relay: AsyncEngine, org: Org, who: Person | None = None
) -> tuple[Any, str]:
    """Asks, lets the worker do it, and gives the request and what came of it."""
    asked = await ask_ai(org, who=who)
    assert await run_next(relay, world.run) == 1
    now = await of(org, asked, who=who)
    assert (now["state"], now["why"]) == ("done", None)
    return now, now["proposal_id"]


def kept(id: str) -> Any:
    return owner("SELECT * FROM ai.proposal WHERE id = :p", p=id)[0]


@pytest.fixture
def two_facts(replies: Any) -> Any:  # noqa: F811
    """Looks at the task, and writes about it and the project."""

    def use(org: Org) -> list[Question]:
        async def reply(q: Question, n: int) -> Answer:
            if not n % 2:
                return looks(("read_task", {"id": org.task["id"]}))
            return wrote(
                ("{F1.name} goes on.", ["F1"]),
                ("{F2.title} is number {F2.number}.", ["F2"]),
                ("Both fit together.", ["F1", "F2"]),
            )

        return replies(reply)  # type: ignore[no-any-return]

    return use


# --- from an answer to a proposal ---------------------------------------------------


@pytest.mark.parametrize("speaks", ["anthropic", "openai"])
async def test_a_proposal(world: World, relay_engine: AsyncEngine, model: str, speaks: str) -> None:
    """With a whole model behind it, in both formats."""
    org = await on(world, f"Proposes {speaks}")
    address = model if speaks == "anthropic" else f"{model}/v1"
    made = await add(org, speaks=speaks, address=address, model="good", key=KEY)
    async with world.run.db.transaction(Module.AI, org_id=org.id) as tx:
        await world.found_able(tx, UUID(made["id"]))
    asked = await ask_ai(org)
    assert asked["proposal_id"] is None
    await run_next(relay_engine, world.run)
    now = await of(org, asked)
    shown = await proposal(org, now["proposal_id"])
    assert shown == {
        "id": now["proposal_id"], "run_id": asked["id"], "feature": "try_out",
        "project_id": org.project["id"], "state": "open", "made_at": shown["made_at"],
        "settled_at": None, "left_out": 0,
        "sentences": [
            {"part": "title", "text": "words", "sources": ["F1"]},
            {"part": "more", "text": "words", "sources": ["F1"]},
        ],
        "sources": [
            {"id": "F1", "kind": "project", "record_id": org.project["id"],
             "text": "The name of the project is Website."},
        ],
    }  # fmt: skip


@pytest.mark.parametrize("speaks", ["anthropic", "openai"])
async def test_a_model_that_corrects_itself(
    world: World, relay_engine: AsyncEngine, model: str, speaks: str
) -> None:
    org = await on(world, f"Corrects {speaks}")
    address = model if speaks == "anthropic" else f"{model}/v1"
    made = await add(org, speaks=speaks, address=address, model="careless", key=KEY)
    async with world.run.db.transaction(Module.AI, org_id=org.id) as tx:
        await world.found_able(tx, UUID(made["id"]))
    asked, id = await proposed(world, relay_engine, org)
    assert [kind for kind, _ in steps(asked)] == [
        "said", "answered", "looked_up", "answered", "checked",
        # The stand-in looks again before each answer
        "answered", "looked_up", "answered",
    ]  # fmt: skip
    said = steps(asked)[4][1]["text"]
    assert "a source that you were not given" in said
    assert "a link or an address" in said
    assert {s["text"] for s in (await proposal(org, id))["sentences"]} == {"words"}


async def test_twice_and_no_more(world: World, relay_engine: AsyncEngine, model: str) -> None:
    org = await ready(world, model, "stubborn")
    asked = await ask_ai(org)
    await run_next(relay_engine, world.run)
    assert await ended(org, asked) == ("failed", "not_good")
    assert (await of(org, asked))["proposal_id"] is None
    kinds = [kind for kind, _ in steps(asked)]
    assert (kinds.count("checked"), kinds.count("answered")) == (3, 6)
    assert owner("SELECT FROM ai.proposal p WHERE run_id = :r", r=asked["id"]) == []


async def test_all_that_was_wrong_counts_together(
    world: World,
    relay_engine: AsyncEngine,
    replies: Any,  # noqa: F811
    model: str,
) -> None:
    org = await ready(world, model)
    bad = wrote(("It is 5 days late.", ["F1"]))
    unusable = Answer("misshapen", Tokens(10, 5))
    for answers, why in (
        ([bad, unusable, bad, GOOD], "not_good"),
        ([bad, unusable, unusable, GOOD], "no_answer"),
        ([unusable, bad, GOOD], None),
    ):

        async def reply(q: Question, n: int, of: list[Answer] = answers) -> Answer:
            return of[n]

        asked_of_it = replies(reply)
        asked = await ask_ai(org)
        await run_next(relay_engine, world.run)
        assert await ended(org, asked) == ("failed" if why else "done", why)
        assert len(asked_of_it) == 3
        # What was said before stays as it was, and only grows
        for before, after in pairwise(asked_of_it):
            assert after.turns[: len(before.turns)] == before.turns
        said = asked_of_it[-1].turns[-1]
        assert isinstance(said, Said)
        assert "a figure that you wrote yourself" in said.text


async def test_nothing_to_report(
    world: World,
    relay_engine: AsyncEngine,
    replies: Any,  # noqa: F811
    model: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from pydantic import BaseModel

    class Maybe(BaseModel):
        more: list[Sentence]

    monkeypatch.setitem(FEATURES, "try_out", dataclasses.replace(TRY_OUT, shape=Maybe))
    org = await ready(world, model)

    async def nothing(q: Question, n: int) -> Answer:
        return Answer("done", Tokens(10, 5), "{}", shaped=Maybe(more=[]), turn={})

    replies(nothing)
    _, id = await proposed(world, relay_engine, org)
    shown = await proposal(org, id)
    assert (shown["sentences"], shown["sources"], shown["left_out"]) == ([], [], 0)


async def test_only_what_it_rests_on_is_kept(
    world: World,
    relay_engine: AsyncEngine,
    replies: Any,  # noqa: F811
    model: str,
) -> None:
    org = await ready(world, model)

    async def reply(q: Question, n: int) -> Answer:
        if not n:
            return looks(("read_task", {"id": org.task["id"]}), ("look", {"what": "code"}))
        # The placeholder is its source, though it does not say so
        return wrote(("It goes on, see {F3.code}.", []))

    replies(reply)
    _, id = await proposed(world, relay_engine, org)
    assert list(kept(id).facts) == ["F3"]
    # Kept with its placeholder, and filled in when it is opened
    assert kept(id).draft[0] == {
        "part": "title", "text": "It goes on, see {F3.code}.", "sources": ["F3"]
    }  # fmt: skip
    assert (await proposal(org, id))["sentences"][0]["text"] == "It goes on, see WEB."


async def test_what_vanished_while_it_was_written(
    world: World,
    relay_engine: AsyncEngine,
    replies: Any,  # noqa: F811
    model: str,
) -> None:
    org = await ready(world, model)

    async def reply(q: Question, n: int) -> Answer:
        if not n:
            return looks(("read_task", {"id": org.task["id"]}))
        if n == 1:
            r = await org.owner.http.delete(
                f"{org.path}/tasks/{org.task['id']}", headers={"If-Match": '"1"'}
            )
            assert r.status_code in (200, 204), r.text
            return wrote(("{F2.title} goes on.", ["F2"]))
        return GOOD

    asked_of_it = replies(reply)
    await proposed(world, relay_engine, org)
    said = asked_of_it[2].turns[-1]
    assert isinstance(said, Said)
    assert "F2 can no longer be used" in said.text


# --- who sees it, and what of it ------------------------------------------------------


async def test_only_who_asked(world: World, relay_engine: AsyncEngine, model: str) -> None:
    org = await ready(world, model)
    lead = await world.join(org, project_role="lead")
    _, id = await proposed(world, relay_engine, org, lead)
    # Not even the owner, who leads the same project
    for who in (org.owner, org.member, org.viewer):
        await proposal(org, id, 404, who)
        await act(org, id, "take", 404, who)
        await act(org, id, "refuse", 404, who)
    await proposal(org, str(uuid7()), 404)
    await proposal(org, id, 200, lead)
    # They lead it no longer, but still work on it, or do not work on it at all
    path = f"{org.path}/projects/{org.project['id']}/members/{lead.id}"
    now = await org.owner.http.get(f"{org.path}/projects/{org.project['id']}/members")
    assert now.status_code == 200, now.text
    assert (await org.owner.http.delete(path)).status_code == 204
    await proposal(org, id, 404, lead)
    await act(org, id, "take", 404, lead)
    assert kept(id).state == "open"


async def test_what_they_may_no_longer_see_is_left_out(
    world: World, relay_engine: AsyncEngine, two_facts: Any, model: str
) -> None:
    org = await ready(world, model)
    two_facts(org)
    _, id = await proposed(world, relay_engine, org)
    shown = await proposal(org, id)
    assert [s["text"] for s in shown["sentences"]] == [
        "Website goes on.", "First is number 1.", "Both fit together.",
    ]  # fmt: skip
    assert [(s["id"], s["kind"], s["record_id"]) for s in shown["sources"]] == [
        ("F1", "project", org.project["id"]), ("F2", "task", org.task["id"]),
    ]  # fmt: skip
    # It says what was so then
    r = await org.owner.http.patch(
        f"{org.path}/tasks/{org.task['id']}", json={"title": "Renamed"},
        headers={"If-Match": '"1"'},
    )  # fmt: skip
    assert r.status_code == 200, r.text
    assert "First is number 1." in str(await proposal(org, id))
    r = await org.owner.http.delete(
        f"{org.path}/tasks/{org.task['id']}", headers={"If-Match": '"2"'}
    )
    assert r.status_code in (200, 204), r.text
    for shown in (await proposal(org, id), await act(org, id, "take", 200)):
        assert [s["text"] for s in shown["sentences"]] == ["Website goes on."]
        assert [s["id"] for s in shown["sources"]] == ["F1"]
        assert shown["left_out"] == 2
        assert "First" not in str(shown)


# --- taking and refusing ----------------------------------------------------------------


async def test_taking_and_refusing(world: World, relay_engine: AsyncEngine, model: str) -> None:
    org = await ready(world, model)
    asked, id = await proposed(world, relay_engine, org)
    before = (await org.owner.http.get(f"{org.path}/projects/{org.project['id']}")).json()
    first = await act(org, id, "take", 200)
    assert (first["state"], len(first["sentences"])) == ("taken", 2)
    # Pressed twice
    assert await act(org, id, "take", 200) == first == await proposal(org, id)
    late = await act(org, id, "refuse", 409)
    assert (late["code"], late["state"]) == ("ai_settled", "taken")
    # It gave a text and changed nothing
    after = (await org.owner.http.get(f"{org.path}/projects/{org.project['id']}")).json()
    assert after == before
    told = [
        r.payload["data"]
        for r in await _outbox(relay_engine, org)
        if r.payload["type"] == RUN_CHANGED.name and r.payload["subject"] == asked["id"]
    ]
    assert [t["changed"] for t in told] == [[], ["proposal"]]
    assert told[1]["people"] == [str(org.owner.id)]

    refused, id = await proposed(world, relay_engine, org)
    assert steps(refused)
    await act(org, id, "refuse", 422, reason="I did not like it")
    await act(org, id, "refuse", 204, reason="incomplete")
    await act(org, id, "refuse", 204, reason="wording")
    assert (kept(id).state, kept(id).reason) == ("refused", "incomplete")
    assert (await act(org, id, "take", 409))["code"] == "ai_settled"
    # The screen says that it is gone, so it is: the draft, and what the model wrote before
    assert (kept(id).draft, kept(id).facts, steps(refused)) == (None, None, [])
    shown = await proposal(org, id)
    assert (shown["state"], shown["sentences"], shown["sources"]) == ("refused", [], [])
    # What was taken stays for 30 days
    assert steps(asked)
    _, id = await proposed(world, relay_engine, org)
    await act(org, id, "refuse", 204)
    assert (kept(id).state, kept(id).reason) == ("refused", None)
    r = await org.owner.http.get("/v1/me/copy")
    [mine] = [o for o in r.json()["organizations"] if o["id"] == str(org.id)]
    assert [(a["proposal"], a["reason"]) for a in mine["asked_of_ai"]] == [
        ("taken", None), ("refused", "incomplete"), ("refused", None),
    ]  # fmt: skip


async def test_both_at_once(world: World, relay_engine: AsyncEngine, model: str) -> None:
    org = await ready(world, model)
    _, id = await proposed(world, relay_engine, org)
    http, path = org.owner.http, f"{org.path}/ai/proposals/{id}"
    done = await asyncio.gather(
        *(http.post(f"{path}/take") for _ in range(3)),
        *(http.post(f"{path}/refuse", json={}) for _ in range(3)),
    )
    codes = [r.status_code for r in done]
    assert codes in ([200] * 3 + [409] * 3, [409] * 3 + [204] * 3)


# --- when it ends without either ----------------------------------------------------------


async def test_off_hides_and_ends_it(world: World, relay_engine: AsyncEngine, model: str) -> None:
    org = await ready(world, model)
    used_, taken = await proposed(world, relay_engine, org)
    await act(org, taken, "take", 200)
    asked, id = await proposed(world, relay_engine, org)
    # Our stop only hides it: that is not what the organization chose
    _stop()
    for what, want in (("take", 409), ("refuse", 409)):
        assert (await act(org, id, what, want))["code"] == "ai_off"
    assert (await proposal(org, id, 409))["code"] == "ai_off"
    _stop(org)
    assert (await proposal(org, id))["state"] == "open"
    # The limit is not the switch
    version = (await look(org))["version"]
    r = await org.owner.http.patch(
        f"{org.path}/ai/setting", json={"monthly_limit": 9_000_000},
        headers={"If-Match": f'"{version}"'},
    )  # fmt: skip
    assert r.status_code == 200, r.text
    assert (await proposal(org, id))["state"] == "open"
    assert steps(asked)
    await switch(org, version + 1, False)
    assert (await proposal(org, id, 409))["code"] == "ai_off"
    await switch(org, version + 2, True)
    shown = await proposal(org, id)
    assert (shown["state"], shown["sentences"], shown["sources"]) == ("ended", [], [])
    assert (kept(id).draft, kept(id).facts) == (None, None)
    assert (await act(org, id, "take", 409))["state"] == "ended"
    # Nor is it anywhere else
    assert steps(asked) == []
    r = await org.owner.http.get(f"{org.path}/ai/runs/{asked['id']}/facts")
    assert (r.status_code, r.json()) == (200, [])
    # What someone took is theirs
    assert (await proposal(org, taken))["state"] == "taken"
    assert steps(used_)


async def test_switched_off_just_as_it_is_done(
    world: World,
    relay_engine: AsyncEngine,
    replies: Any,  # noqa: F811
    model: str,
) -> None:
    """Nobody has noticed yet that it is off, so this must be looked at as it is written down."""
    org = await ready(world, model)

    async def reply(q: Question, n: int) -> Answer:
        await switch(org, (await look(org))["version"], False)
        return GOOD

    replies(reply)
    asked = await ask_ai(org)
    await run_next(relay_engine, world.run)
    assert await ended(org, asked) == ("failed", "off")
    assert owner("SELECT FROM ai.proposal WHERE run_id = :r", r=asked["id"]) == []


async def test_switching_off_waits_for_one_that_is_being_kept(world: World, model: str) -> None:
    org = await ready(world, model)
    asked = await ask_ai(org)
    facts = Facts()
    async with world.run.db.transaction(Module.AI, org_id=org.id) as tx:
        assert await setting.is_on_for_sure(tx)
        off = asyncio.create_task(switch(org, (await look(org))["version"], False))
        await asyncio.sleep(0.3)
        assert not off.done()
        await proposals.save(tx, UUID(asked["id"]), FINE, facts)
    await off
    [row] = owner("SELECT state FROM ai.proposal WHERE run_id = :r", r=asked["id"])
    assert row.state == "ended"


async def test_a_feature_that_is_gone(
    world: World, relay_engine: AsyncEngine, model: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    org = await ready(world, model)
    _, id = await proposed(world, relay_engine, org)
    monkeypatch.delitem(FEATURES, "try_out")
    await proposal(org, id, 404)
    await act(org, id, "take", 404)


async def test_deleting_the_records_takes_them_too(
    world: World, relay_engine: AsyncEngine, model: str
) -> None:
    org = await ready(world, model)
    _, id = await proposed(world, relay_engine, org)
    assert (await org.owner.http.delete(f"{org.path}/ai/records")).status_code == 204
    await proposal(org, id, 404)
    assert owner("SELECT FROM ai.proposal WHERE org_id = :o", o=org.id) == []


async def test_after_thirty_days_only_what_became_of_it_is_left(
    world: World, relay_engine: AsyncEngine, model: str
) -> None:
    org = await ready(world, model)
    found = {}
    for what in ("take", "refuse", None, "new"):
        run, id = await proposed(world, relay_engine, org)
        found[what] = id
        if what in ("take", "refuse"):
            await act(org, id, what, 200 if what == "take" else 204, **(
                {"reason": "wrong"} if what == "refuse" else {}
            ))  # fmt: skip
        if what != "new":
            owner(
                "UPDATE ai.run SET ended_at = now() - interval '30 days 1 s' WHERE id = :r",
                r=run["id"],
            )
    assert await running.forget_old(relay_engine) == 3
    left = {what: kept(id) for what, id in found.items()}
    assert {what: (r.state, r.reason) for what, r in left.items()} == {
        "take": ("taken", None), "refuse": ("refused", "wrong"), None: ("ended", None),
        "new": ("open", None),
    }  # fmt: skip
    for what, id in found.items():
        assert (left[what].draft is None) == (what != "new")
        assert (left[what].facts is None) == (what != "new")
        await proposal(org, id, 200 if what == "new" else 404)


async def test_the_job_that_forgets_cannot_read_a_draft(world: World) -> None:
    from sqlalchemy import text
    from sqlalchemy.exc import ProgrammingError

    from core.kit.config import settings

    relay = create_async_engine(settings().relay_database_url)
    try:
        for column in ("draft", "facts", "reason"):
            with pytest.raises(ProgrammingError, match="permission denied"):
                async with relay.connect() as conn:
                    await conn.execute(text(f"SELECT {column} FROM ai.proposal"))
    finally:
        await relay.dispose()


async def test_the_scope_is_the_project(world: World, model: str) -> None:
    """What `sees` answers for the feature that we test with, so that the tests above mean it."""
    from core.ai.facts import Source
    from core.ai.features import Scope

    org = await ready(world, model)
    r = await org.owner.http.post(f"{org.path}/projects", json={"name": "Other", "code": "OTH"})
    other = r.json()["id"]
    r = await org.owner.http.post(f"{org.path}/tasks", json={"project_id": other, "title": "Else"})
    acting = await acting_for(world.run, org.id, org.owner.id)
    assert acting
    here = {Source("project", UUID(org.project["id"])), Source("task", UUID(org.task["id"]))}
    away = {
        Source("project", UUID(other)), Source("task", UUID(r.json()["id"])),
        Source("task", UUID(world.b.task["id"])), Source("comment", UUID(org.task["id"])),
    }  # fmt: skip
    scope = Scope(world.run, acting, UUID(org.project["id"]), date(2026, 3, 9))
    assert await TRY_OUT.sees(scope, here | away) == here
