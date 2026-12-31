"""The status draft: what it is given, who may have it, and what becomes of it."""

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid7

import pytest
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncEngine

from core.ai import status_draft
from core.ai.facts import Sentence
from core.ai.running import run_next
from core.ai.status_draft import StatusDraft
from core.ai.talk import Answer, Tokens
from core.kit.db import Module
from tests.test_ai import _stop, _stopped_again, look, switch  # noqa: F401
from tests.test_ai_proposals import act, proposal
from tests.test_ai_runs import (  # noqa: F401
    _nothing_waits,
    ask_ai,
    ended,
    of,
    ready,
    replies,
    steps,
)
from tests.test_approvals import client, wanted
from tests.test_comments import say
from tests.test_files import ask
from tests.test_money import budget
from tests.test_undoing import bulk, now
from tests.test_work import change, new_task
from tests.world import Org, Person, World
from tests.world import said as said_

TODAY = datetime.now(UTC).date()


def on(days: int) -> str:
    return (TODAY + timedelta(days=days)).isoformat()


def said(days: int) -> str:
    day = TODAY + timedelta(days=days)
    return f"{day.day} {day:%B %Y}"


async def post(org: Org, want: int = 201, who: Person | None = None, **body: Any) -> Any:
    path = f"/projects/{org.project['id']}/updates"
    body = {"health": "on_track", "reason": "It goes on"} | body
    return await ask(org, who or org.owner, path, want, method="POST", json=body)


async def status_of(org: Org) -> dict[str, str]:
    view = await ask(org, org.owner, f"/projects/{org.project['id']}")
    return {s["category"]: s["id"] for s in view["statuses"]}


async def draft(org: Org, want: int = 202, who: Person | None = None, **more: Any) -> Any:
    return await ask_ai(org, want, who, feature="status_draft", **more)


async def drafted(world: World, relay: AsyncEngine, org: Org) -> Any:
    """The proposal that comes of asking."""
    asked = await draft(org, today=TODAY.isoformat())
    assert await run_next(relay, world.run) == 1
    done = await of(org, asked)
    assert (done["state"], done["why"]) == ("done", None)
    return await proposal(org, done["proposal_id"])


async def facts(org: Org, run: Any, want: int = 200, who: Person | None = None) -> Any:
    return await ask(org, who or org.owner, f"/ai/runs/{run['id']}/facts", want)


async def waiting(org: Org, who: Person | None = None) -> Any:
    return await ask(org, who or org.owner, f"/ai/runs?project_id={org.project['id']}")


# --- what it is given --------------------------------------------------------


async def test_it_gets_what_happened_since_the_last_status(
    world: World, relay_engine: AsyncEngine, settle: Any, model: str
) -> None:
    org = await ready(world, model, "tells", "basic")
    done = (await status_of(org))["done"]
    old = await new_task(org, title="Old news")
    await change(org, org.owner, old, 1, status_id=done)
    slips = await new_task(org, title="Slips", due_on=on(5))
    twice = await new_task(org, title="There and back", due_on=on(5))
    dated = await new_task(org, title="Dated at last")
    open_end = await new_task(org, title="Open end", due_on=on(9))
    await post(org, health="at_risk", reason="The supplier is slow")

    ready_now = await new_task(org, title='The "blue" sign')
    await change(org, org.owner, ready_now, 1, status_id=done)
    await new_task(org, title="Forgotten", due_on=on(-3))
    await change(org, org.owner, slips, 1, due_on=on(7))
    await change(org, org.owner, slips, 2, due_on=on(12))
    await change(org, org.owner, twice, 1, due_on=on(6))
    await change(org, org.owner, twice, 2, due_on=on(5))
    await change(org, org.owner, dated, 1, due_on=on(8))
    await change(org, org.owner, open_end, 1, due_on=None)
    await client(world, org, "Kim")
    mark = await new_task(org, title="Opening", milestone=True, due_on=on(30))
    await wanted(org, task_id=mark["id"])
    file = await world.file(org, org.owner, "Plan.txt", b"A plan")
    await world.scanned()
    await wanted(org, file_id=file["id"], file_version=1)
    await settle()

    asked = await draft(org, today=TODAY.isoformat())
    assert await run_next(relay_engine, world.run) == 1
    found = {(f["kind"], f["text"]) for f in await facts(org, asked)}
    assert {
        ("project", "The last status is from " + said(0) + ". It said that the project is at risk,"
                    " and: The supplier is slow"),
        ("task", f'The task The "blue" sign was finished on {said(0)}.'),
        ("task", f"Forgotten was due on {said(-3)}. It is 3 days late and not done."),
        ("task", f"Slips is now planned for {said(12)}, no longer for {said(5)}."),
        ("task", f"Open end was planned for {said(9)}. It has no date any more."),
        ("task", f"On {said(0)} the client was asked to approve Opening. They have not decided"
                 " yet."),
        ("task", f"A milestone that comes next is Opening. It is due on {said(30)}."),
        ("file", f"On {said(0)} the client was asked to approve the file Plan.txt. They have not"
                 " decided yet."),
        ("project", "Finished since the last status: 1 task. Added: 3 tasks."),
    } <= found  # fmt: skip
    every = " ".join(text for _, text in found)
    me = (await org.owner.http.get("/v1/me")).json()["user"]["name"]
    for no in ("Old news", "There and back", "Dated at last", me):
        assert no not in every
    # And that is what the model saw, in the same words
    kind, data = steps(asked)[0]
    assert kind == "said"
    assert '{F1.name}="' in data["text"]


async def test_without_a_status_it_begins_with_the_project(
    world: World, relay_engine: AsyncEngine, model: str
) -> None:
    org = await ready(world, model, "tells", "basic")
    seen = await drafted(world, relay_engine, org)
    texts = [s["text"] for s in seen["sentences"]]
    assert f"No status was posted yet. The project was added on {said(0)}." in texts
    assert seen["left_out"] == 0


async def test_late_is_counted_from_where_the_person_is(
    world: World, relay_engine: AsyncEngine, model: str
) -> None:
    org = await ready(world, model, "tells", "basic")
    await new_task(org, title="Due now", due_on=on(0))
    found = []
    for days in (0, 1):
        asked = await draft(org, today=on(days))
        assert await run_next(relay_engine, world.run) == 1
        found.append(any("Due now was due" in f["text"] for f in await facts(org, asked)))
    assert found == [False, True]
    await draft(org, 422, today=on(2))
    await draft(org, 422, today="2020-01-01")


async def test_the_budget_is_only_for_who_may_see_it(
    world: World, relay_engine: AsyncEngine, model: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    org = await ready(world, model, "tells", "basic")
    await budget(org, seconds=360_000)
    seen = await drafted(world, relay_engine, org)
    assert [s["text"] for s in seen["sources"] if s["kind"] == "budget"] == [
        s["text"] for s in seen["sentences"] if "of the budget is used" in s["text"]
    ]
    assert any(s["kind"] == "budget" for s in seen["sources"])

    async def no(scope: Any) -> bool:
        return False

    monkeypatch.setattr(status_draft, "_may_see_budget", no)
    # What was drafted before leaves it out now, and a new one never hears of it
    later = await proposal(org, seen["id"])
    assert (later["left_out"], len(later["sentences"])) == (1, len(seen["sentences"]) - 1)
    assert not any(s["kind"] == "budget" for s in later["sources"])
    await act(org, seen["id"], "refuse", 204)
    again = await drafted(world, relay_engine, org)
    assert not any("budget" in s["text"] for s in again["sentences"])


async def test_no_model_is_asked_when_nothing_happened(
    world: World,
    relay_engine: AsyncEngine,
    model: str,
    settle: Any,
    replies: Any,  # noqa: F811
) -> None:
    """One that is asked for a text writes one, also about nothing."""
    org = await ready(world, model, level="basic")

    async def reply(q: Any, n: int) -> Answer:
        return Answer("done", Tokens(1, 1), "{}", shaped=StatusDraft(sentences=[]), turn={})

    questions = replies(reply)

    async def is_asked() -> bool:
        before = len(questions)
        seen = await drafted(world, relay_engine, org)
        assert (seen["sentences"], seen["left_out"]) == ([], 0)
        return len(questions) > before

    async def patched(**values: Any) -> None:
        path = f"{org.path}/projects/{org.project['id']}"
        version = (await org.owner.http.get(path)).json()["version"]
        r = await org.owner.http.patch(path, json=values, headers={"If-Match": f'"{version}"'})
        assert r.status_code == 200, r.text

    # Without a status everything is new
    assert await is_asked()
    await patched(due_on=on(60))
    await client(world, org, "Kim")
    file = await world.file(org, org.owner, "Plan.txt", b"A plan")
    await world.scanned()
    late = await new_task(org, title="Was late then", due_on=on(-3))
    today = await new_task(org, title="Due today", due_on=on(0))
    waits = await new_task(org, title="Waits")
    assert (await change(org, org.owner, waits, 1, client_visible=True)).status_code == 200
    slips = await new_task(org, title="Slips", due_on=on(5))
    mark = await new_task(org, title="Opening", milestone=True, due_on=on(30))
    done = (await status_of(org))["done"]
    await post(org)
    assert not await is_asked()
    # Of these a status says nothing
    await change(org, org.owner, late, 1, title="Another title")
    await say(org, org.owner, said_("Hello"), task_id=late["id"])
    assert not await is_asked()

    async def finishes() -> None:
        await change(org, org.owner, late, 2, status_id=done)

    async def comes() -> None:
        await new_task(org, title="New")

    async def moves() -> None:
        await change(org, org.owner, slips, 1, due_on=on(8))

    async def turns() -> None:
        await change(org, org.owner, waits, 2, waits_for_client=True)

    async def ends_later() -> None:
        await patched(due_on=on(90))

    async def begins() -> None:
        await patched(status="active")

    async def asks_for_a_milestone() -> None:
        await wanted(org, task_id=mark["id"])
        await settle()

    async def asks_for_a_file() -> None:
        await wanted(org, file_id=file["id"], file_version=1)
        await settle()

    for happens in (
        finishes, comes, moves, turns, ends_later, begins, asks_for_a_milestone, asks_for_a_file,
    ):  # fmt: skip
        await happens()
        assert await is_asked(), happens.__name__
        await post(org)
        assert not await is_asked(), happens.__name__
    # And one that was due on the day of the last status is late a day later
    asked = await draft(org, today=on(1))
    before = len(questions)
    assert await run_next(relay_engine, world.run) == 1
    assert (len(questions) - before, today["title"]) == (1, "Due today")
    assert (await of(org, asked))["state"] == "done"


def test_a_draft_stays_short() -> None:
    one = Sentence(text="It goes on.", sources=["F1"])
    StatusDraft(sentences=[])
    StatusDraft(sentences=[one] * 10)
    with pytest.raises(ValidationError):
        StatusDraft(sentences=[one] * 11)


# --- who may have it ---------------------------------------------------------


async def test_only_who_may_post_a_status_gets_a_draft(
    world: World, relay_engine: AsyncEngine, model: str
) -> None:
    org = await ready(world, model, "tells", "basic")
    for role in ("manager", "contributor", "viewer"):
        await draft(org, 403, await world.join(org, project_role=role))
    await draft(org, 404, world.b.owner)
    seen = await drafted(world, relay_engine, org)
    path = f"/projects/{org.project['id']}/archive"
    await org.owner.http.post(f"{org.path}{path}", headers={"If-Match": '"1"'})
    view = await ask(org, org.owner, f"/projects/{org.project['id']}")
    assert view["archived_at"]
    assert (await draft(org, 409))["code"] == "project_archived"
    assert (await proposal(org, seen["id"], 409))["code"] == "project_archived"


async def test_a_task_that_went_elsewhere_is_left_out(
    world: World, relay_engine: AsyncEngine, model: str
) -> None:
    org = await ready(world, model, "tells", "basic")
    goes = await new_task(org, title="Goes elsewhere", due_on=on(-2))
    seen = await drafted(world, relay_engine, org)
    assert any("Goes elsewhere" in s["text"] for s in seen["sentences"])
    to = await ask(
        org, org.owner, "/projects", 201, method="POST", json={"name": "Other", "code": "OTHER"}
    )
    await bulk(org, "move", [await now(org, goes)], to_project_id=to["id"])
    later = await proposal(org, seen["id"])
    assert later["left_out"] == 1
    assert "Goes elsewhere" not in str(later)
    assert "Goes elsewhere" not in str(await facts(org, {"id": seen["run_id"]}))


async def test_the_facts_are_there_when_no_draft_is(
    world: World, relay_engine: AsyncEngine, model: str
) -> None:
    org = await ready(world, model, "stubborn", "basic")
    await new_task(org, title="Is late", due_on=on(-1))
    asked = await draft(org, today=TODAY.isoformat())
    assert await run_next(relay_engine, world.run) == 1
    assert await ended(org, asked) == ("failed", "not_good")
    found = await facts(org, asked)
    assert any("Is late" in f["text"] for f in found)
    assert all(set(f) == {"id", "kind", "record_id", "text"} for f in found)
    lead = await world.join(org, project_role="lead")
    await facts(org, asked, 404, lead)
    await facts(org, {"id": uuid7()}, 404)
    await switch(org, (await look(org))["version"], False)
    assert (await facts(org, asked, 409))["code"] == "ai_off"


async def test_nothing_to_report_is_an_answer(
    world: World,
    relay_engine: AsyncEngine,
    model: str,
    replies: Any,  # noqa: F811
) -> None:
    org = await ready(world, model, level="basic")
    empty = Answer("done", Tokens(10, 5), "{}", shaped=StatusDraft(sentences=[]), turn={})

    async def reply(q: Any, n: int) -> Answer:
        return empty

    replies(reply)
    seen = await drafted(world, relay_engine, org)
    assert (seen["sentences"], seen["sources"], seen["left_out"]) == ([], [], 0)


# --- what becomes of it --------------------------------------------------------


async def test_a_screen_finds_again_what_was_asked(
    world: World, relay_engine: AsyncEngine, model: str
) -> None:
    org = await ready(world, model, "tells", "basic")
    lead = await world.join(org, project_role="lead")
    assert await waiting(org) == []
    asked = await draft(org)
    assert [r["id"] for r in await waiting(org)] == [asked["id"]]
    assert await run_next(relay_engine, world.run) == 1
    (found,) = await waiting(org)
    assert (found["id"], found["state"]) == (asked["id"], "done")
    # Another lead of the same project sees nothing of it
    assert await waiting(org, lead) == []
    await act(org, found["proposal_id"], "take", 200)
    assert await waiting(org) == []
    viewer = await world.join(org)
    path = f"{org.path}/ai/runs?project_id={uuid7()}"
    assert (await viewer.http.get(path)).status_code == 404


async def test_a_status_says_that_ai_drafted_it(world: World) -> None:
    org = await world.org("Labels")
    own = await post(org)
    helped = await post(org, ai_run_id=str(uuid7()), reason="Changed by hand")
    assert (own["drafted_with_ai"], helped["drafted_with_ai"]) == (False, True)
    listed = await ask(org, org.owner, f"/projects/{org.project['id']}/updates")
    assert [u["drafted_with_ai"] for u in listed["items"]] == [True, False]
    assert "ai_run_id" not in listed["items"][0]


async def test_screens_hear_of_ai_only_where_it_helps(world: World, model: str) -> None:
    async def told(who: Person) -> bool:
        me = (await who.http.get("/v1/me")).json()
        return bool(next(o["ai"] for o in me["organizations"] if o["id"] == str(org.id)))

    org = await ready(world, model, level="not_enough")
    guest = await client(world, org, "Kim")
    member = await world.join(org)
    assert not await told(org.owner)
    used = await ask(org, org.owner, "/ai/connections")
    async with world.run.db.transaction(Module.AI, org_id=org.id) as tx:
        await world.found_able(tx, UUID(used["items"][0]["id"]), "basic")
    assert [await told(p) for p in (org.owner, member, guest)] == [True, True, False]
    await switch(org, (await look(org))["version"], False)
    assert not await told(member)
