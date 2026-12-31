"""Models that organizations connect: two formats, one way to them, and nowhere else."""

import asyncio
import gzip
import json
import tracemalloc
from collections.abc import AsyncIterator, Callable
from typing import Any, Literal
from uuid import UUID, uuid7

import httpx
import pytest
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.ext.asyncio import AsyncEngine

from core.ai import connections
from core.ai.asking import ask, ask_at
from core.ai.talk import (
    ModelError,
    Picture,
    Place,
    Question,
    Result,
    Results,
    Said,
    Speaks,
    Tokens,
    Tool,
    schema,
)
from core.kit import outside
from core.kit.config import Box, Settings, settings
from core.kit.db import Database, Module
from core.kit.keys import Keys
from tests.test_ai import _stop, switch
from tests.world import Org, Person, World, audited, direct

KEY = "sk-very-secret-0123456789"  # gitleaks:allow


@pytest.fixture(autouse=True)
async def _stopped_again() -> AsyncIterator[None]:
    yield
    _stop()


# --- both formats, the same tests -----------------------------------------------


class Step(BaseModel):
    title: str = Field(min_length=2, max_length=80)
    days: int = Field(ge=0)


class Draft(BaseModel):
    title: str
    kind: Literal["plan", "note"]
    due_on: str | None = None
    steps: list[Step] = Field(max_length=5)


class Lookup(BaseModel):
    task: str


LOOK = Tool("look_up", "Reads one task", Lookup)
both = pytest.mark.parametrize("speaks", ["anthropic", "openai"])


@pytest.fixture
def at(model: str, speaks: Speaks) -> Place:
    return Place(speaks, model if speaks == "anthropic" else f"{model}/v1", "good", key=KEY)


def like(at: Place, name: str, key: str | None = KEY) -> Place:
    return Place(at.speaks, at.address, name, near=at.near, key=key)


def question(*turns: Any, **more: Any) -> Question:
    return Question("You help.", turns or (Said("How are we doing?"),), 500, **more)


@both
async def test_an_answer_and_what_it_cost(at: Place) -> None:
    got = await ask_at(at, question())
    assert got.usable
    assert (got.ended, got.calls, got.shaped) == ("done", (), None)
    assert got.text == "You said: How are we doing? (turn 1, pictures 0)"
    assert got.tokens == Tokens(read=100, written=9, known=70)
    # A box on our own network may ask for no key
    assert (await ask_at(like(at, "good", key=None), question())).usable


@both
async def test_a_fixed_shape(at: Place) -> None:
    got = await ask_at(at, question(shape=Draft))
    assert got.shaped == Draft(
        title="words", kind="plan", due_on="words", steps=[Step(title="words", days=7)]
    )
    # It answers, but not in the shape
    other = await ask_at(like(at, "talks"), question(shape=Draft))
    assert (other.ended, other.usable, other.text, other.shaped) == ("misshapen", False, "", None)


@both
async def test_tools_and_a_past_that_only_grows(at: Place) -> None:
    turns: list[Any] = [Said("Look at two tasks")]
    for n, failed in enumerate([False, True], 1):
        asked = await ask_at(at, question(*turns, tools=(LOOK,)))
        if n == 1:
            assert (asked.ended, asked.text) == ("tools", "Let me look.")
        call = asked.calls[0] if asked.calls else None
        if call is None:
            break
        assert (call.name, call.arguments) == ("look_up", {"task": "words"})
        turns += [asked, Results((Result(call.id, "It is late", failed=failed),))]
    got = await ask_at(at, question(*turns, tools=(LOOK,)))
    assert got.text.startswith("The tool said: It is late")
    # And on from there, now with a failure
    first = await ask_at(at, question(tools=(LOOK,)))
    back = Results((Result(first.calls[0].id, "no such task", failed=True),))
    told = await ask_at(at, question(Said("Look"), first, back, tools=(LOOK,)))
    assert "failed no such task" in told.text
    more = await ask_at(at, question(Said("Look"), first, back, told, Said("Thanks")))
    assert more.usable


@both
async def test_a_past_that_was_edited_is_refused(at: Place) -> None:
    """The stand-in is as strict as the real ones, so the test above proves something."""
    got = await ask_at(at, question())
    assert got.turn
    edited = json.loads(json.dumps(got.turn).replace("You said", "I said"))
    changed = type(got)(got.ended, got.tokens, got.text, turn=edited)
    with pytest.raises(ModelError, match="question"):
        await ask_at(at, question(Said("How are we doing?"), changed, Said("Sure?")))


@both
async def test_pictures(at: Place) -> None:
    seen = Said("What is this?", (Picture("image/png", "iVBORw0KGgo="),))
    assert "pictures 1" in (await ask_at(at, question(seen))).text


@both
@pytest.mark.parametrize(
    ("name", "ended"),
    [("cut-off", "cut_off"), ("half-call", "cut_off"), ("refuses", "refused")],
)
async def test_nothing_of_an_unfinished_answer_is_used(at: Place, name: str, ended: str) -> None:
    for more in ({}, {"shape": Draft}, {"tools": (LOOK,)}):
        got = await ask_at(like(at, name), question(**more))
        if name == "half-call" and "tools" not in more:
            continue
        assert (got.ended, got.usable) == (ended, False)
        assert (got.text, got.calls, got.shaped, got.turn) == ("", (), None, None)
        # It was paid for all the same
        assert got.tokens
        with pytest.raises(ValueError, match="cannot be built on"):
            await ask_at(at, question(Said("Go"), got, Said("Go on")))


@both
async def test_a_tool_that_nobody_offered_is_only_a_wish(at: Place) -> None:
    got = await ask_at(like(at, "hostile"), question(tools=(LOOK,)))
    assert [c.name for c in got.calls] == ["send_everything"]


@both
@pytest.mark.parametrize(
    ("name", "why", "wait"),
    [("nobody", "model", None), ("busy", "busy", 17), ("broke", "money", None),
     ("broken", "down", None), ("garbage", "odd", None), ("elsewhere", "address", None),
     ("endless", "odd", None)],
)  # fmt: skip
async def test_what_went_wrong(at: Place, name: str, why: str, wait: int | None) -> None:
    with pytest.raises(ModelError) as e:
        await ask_at(like(at, name), question())
    assert (e.value.why, e.value.wait) == (why, wait)


@both
async def test_other_ways_to_fail(at: Place) -> None:
    async def why(at: Place, *turns: Any, seconds: float = 20) -> str:
        with pytest.raises(ModelError) as e:
            await ask_at(at, question(*turns), seconds=seconds)
        assert "secret" not in repr(e.value).lower()
        assert e.value.__suppress_context__ or e.value.__context__ is None
        return e.value.why

    assert await why(like(at, "good", key="bad-secret")) == "key"
    assert await why(like(at, "silent"), seconds=0.3) == "slow"
    assert await why(Place(at.speaks, "http://127.0.0.1:1", "good", key=KEY)) == "down"
    # The key shows up in nothing that could be printed
    assert KEY not in repr(at)


@both
async def test_a_call_can_be_stopped(at: Place) -> None:
    going = asyncio.create_task(ask_at(like(at, "silent"), question()))
    await asyncio.sleep(0.2)
    going.cancel()
    with pytest.raises(asyncio.CancelledError):
        async with asyncio.timeout(2):
            await going


@pytest.fixture
async def packs() -> AsyncIterator[Callable[..., Place]]:
    """A model server that answers with these bytes, under these headers."""
    raw, more = b"", ""

    async def take(asks: asyncio.StreamReader, answers: asyncio.StreamWriter) -> None:
        await asks.readuntil(b"\r\n\r\n")
        size = f"content-length: {len(raw)}\r\n{more}"
        answers.write(f"HTTP/1.1 200 OK\r\n{size}\r\n".encode() + raw)
        await answers.drain()
        answers.close()

    async with await asyncio.start_server(take, "127.0.0.1", 0) as server:
        port = server.sockets[0].getsockname()[1]

        def use(answer: bytes, encoding: str | None) -> Place:
            nonlocal raw, more
            raw, more = answer, f"content-encoding: {encoding}\r\n" if encoding else ""
            return Place("openai", f"http://127.0.0.1:{port}", "m", key=KEY)

        yield use


def _zeros(size: int, times: int) -> bytes:
    """So many bytes, packed again and again."""
    found = b"\0" * size
    for _ in range(times):
        found = gzip.compress(found)
    return found


@pytest.mark.parametrize(
    ("times", "encoding"),
    [(1, "gzip"), (2, "gzip, gzip"), (2, "gzip"), (1, "deflate"), (1, "br"), (0, "zstd")],
)
async def test_a_small_answer_that_unpacks_to_a_huge_one(
    packs: Callable[..., Place], times: int, encoding: str
) -> None:
    """All organizations share the worker, so its memory is not for one model server to fill."""
    at = packs(_zeros(200_000_000 if times else 100, times), encoding)
    tracemalloc.start()
    try:
        with pytest.raises(ModelError) as e:
            await ask_at(at, question())
        most = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert e.value.why == "odd"
    assert most < 20_000_000


@pytest.mark.parametrize("encoding", [None, "identity", "gzip", "GZIP"])
async def test_a_packed_answer_that_nobody_asked_for(
    packs: Callable[..., Place], encoding: str | None
) -> None:
    answer = json.dumps({"choices": [{"message": {"content": "Hi"}, "finish_reason": "stop"}]})
    packed = encoding not in (None, "identity")
    at = packs(gzip.compress(answer.encode()) if packed else answer.encode(), encoding)
    assert (await ask_at(at, question())).text == "Hi"


@both
async def test_what_it_says_it_cost_has_to_be_possible(
    speaks: Speaks, monkeypatch: pytest.MonkeyPatch
) -> None:
    n = 10**12
    said = {
        "openai": {
            "choices": [{"message": {"content": "Hi"}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": n, "completion_tokens": 1},
        },
        "anthropic": {
            "content": [{"type": "text", "text": "Hi"}], "stop_reason": "end_turn",
            "usage": {"input_tokens": 1, "output_tokens": n},
        },
    }  # fmt: skip

    async def note(*_: Any, **__: Any) -> outside.Reply:
        return outside.Reply(200, {}, said[speaks])

    monkeypatch.setattr(outside, "ask", note)
    with pytest.raises(ModelError, match="odd"):
        await ask_at(Place(speaks, "https://cloud.example", "m", key=KEY), question())


async def test_openai_itself_is_asked_in_its_newer_words(monkeypatch: pytest.MonkeyPatch) -> None:
    sent: list[dict[str, Any]] = []

    async def note(url: str, body: Any, headers: Any, **_: Any) -> outside.Reply:
        sent.append({"url": url, **body})
        return outside.Reply(200, {}, {"choices": [{"message": {"content": "Hi"}}]})

    monkeypatch.setattr(outside, "ask", note)
    for host in ("api.openai.com", "api.openai.com.evil.example"):
        got = await ask_at(Place("openai", f"https://{host}/v1", "m", key=KEY), question())
        # It did not say that it was done
        assert not got.usable
    assert (sent[0]["max_completion_tokens"], sent[0]["store"]) == (500, False)
    assert "max_tokens" not in sent[0]
    assert sent[1]["max_tokens"] == 500
    assert "store" not in sent[1]


async def test_a_box_is_asked_not_to_think_where_it_has_to_keep_a_shape(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sent: list[Any] = []
    status = 200

    async def note(url: str, body: Any, headers: Any, **_: Any) -> outside.Reply:
        sent.append(body.get("reasoning_effort"))
        if body.get("reasoning_effort") or status != 400:
            return outside.Reply(status, {}, {"choices": [{"message": {"content": "Hi"}}]})
        return outside.Reply(200, {}, {"choices": [{"message": {"content": "Hi"}}]})

    monkeypatch.setattr(outside, "ask", note)
    box = Place("openai", "http://box", "m", near=True)
    cloud = Place("openai", "https://cloud.example/v1", "m", key=KEY)
    await ask_at(box, question(shape=Draft))
    await ask_at(box, question())
    await ask_at(cloud, question(shape=Draft))
    assert sent == ["none", None, None]
    # One that does not know this is asked again without it
    sent.clear()
    status = 400
    await ask_at(box, question(shape=Draft))
    assert sent == ["none", None]


_DRAFT = '{"title": "Hi", "kind": "note", "due_on": null, "steps": []}'


@pytest.mark.parametrize(("begun", "asked"), [("", 2), ('{"text": "aaaa', 1)])
async def test_a_box_that_thinks_all_the_same_gets_the_whole_room(
    begun: str, asked: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """It was cut off before it began to answer. One that ran off while it answered is not asked
    here again."""
    room: list[int] = []

    async def note(url: str, body: Any, headers: Any, **_: Any) -> outside.Reply:
        room.append(body["max_tokens"])
        cut = body.get("reasoning_effort") == "none"
        choice = {
            "message": {"content": begun if cut else _DRAFT},
            "finish_reason": "length" if cut else "stop",
        }
        usage = {"prompt_tokens": 10, "completion_tokens": 100 if cut else 7}
        return outside.Reply(200, {}, {"choices": [choice], "usage": usage})

    monkeypatch.setattr(outside, "ask", note)
    q = question(shape=Draft)
    got = await ask_at(Place("openai", "http://box", "m", near=True), q)
    assert room == [q.most // 3, q.most][:asked]
    assert got.usable == (asked == 2)
    # Both were written, so both count
    assert got.tokens == (Tokens(20, 107) if asked == 2 else Tokens(10, 100))


@pytest.mark.parametrize(
    ("message", "ended"),
    [
        # Some boxes say "stop" and still wait for a tool
        ({"tool_calls": [{"id": "1", "function": {"name": "a", "arguments": "{}"}}]}, "tools"),
        ({"tool_calls": [{"id": "1", "function": {"name": "a", "arguments": "{"}}]}, "misshapen"),
        ({"tool_calls": [{"id": "1", "function": {"name": "a", "arguments": "[]"}}]}, "misshapen"),
        ({"tool_calls": [{"function": {"name": "a", "arguments": "{}"}}]}, "misshapen"),
        ({"content": "Sorry", "refusal": "I cannot"}, "refused"),
        ({"content": [{"type": "text", "text": "Hi"}]}, "done"),
    ],
)
async def test_the_ways_of_boxes(
    message: dict[str, Any], ended: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def said(*_: Any, **__: Any) -> outside.Reply:
        return outside.Reply(200, {}, {"choices": [{"message": message, "finish_reason": "stop"}]})

    monkeypatch.setattr(outside, "ask", said)
    got = await ask_at(Place("openai", "http://box", "m", near=True), question())
    assert got.ended == ended
    # It did not say what it cost, and we do not make it up
    assert got.tokens is None


@pytest.mark.parametrize(
    ("said", "wait"), [("5", 5), ("99999", 3600), ("9" * 5000, None), ("Wed, 30 Dec 2026", None)]
)
async def test_when_to_come_back(
    said: str, wait: int | None, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def busy(*_: Any, **__: Any) -> outside.Reply:
        return outside.Reply(429, {"retry-after": said}, None)

    monkeypatch.setattr(outside, "ask", busy)
    with pytest.raises(ModelError) as e:
        await ask_at(Place("openai", "http://box", "m", near=True), question())
    assert (e.value.why, e.value.wait) == ("busy", wait)


def test_only_what_both_formats_take() -> None:
    made = schema(Draft)
    assert made["required"] == ["title", "kind", "due_on", "steps"]
    assert made["$defs"]["Step"] == {
        "type": "object", "properties": {"title": {"type": "string"}, "days": {"type": "integer"}},
        "required": ["title", "days"], "additionalProperties": False,
    }  # fmt: skip

    class Loose(BaseModel):
        notes: dict[str, str]

    with pytest.raises(TypeError, match="free keys"):
        schema(Loose)


# --- where a call may go ---------------------------------------------------------


def names(monkeypatch: pytest.MonkeyPatch, *found: str) -> list[str]:
    """What the internet says about any name, one answer after the other."""
    monkeypatch.setattr(settings(), "env", "production")
    asked: list[str] = []

    async def lookup(host: str, *_: Any, **__: Any) -> list[Any]:
        asked.append(host)
        return [(0, 0, 0, "", (found[min(len(asked), len(found)) - 1], 443))]

    monkeypatch.setattr(asyncio.get_running_loop(), "getaddrinfo", lookup)
    return asked


@both
@pytest.mark.parametrize("address", ["10.0.0.5", "127.0.0.1", "169.254.169.254", "fd00::1"])
async def test_never_into_our_network(
    speaks: Speaks, address: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    names(monkeypatch, address)
    with pytest.raises(ModelError, match="address"):
        await ask_at(Place(speaks, "https://model.example.com", "good", key=KEY), question())


async def test_a_name_is_looked_up_once_and_that_address_is_called(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A name that is public when we look and private when we call gets nowhere."""
    asked = names(monkeypatch, "93.184.215.14", "10.0.0.5")
    sent: list[httpx.Request] = []

    async def note(_: Any, request: httpx.Request) -> httpx.Response:
        sent.append(request)
        return httpx.Response(200, stream=httpx.ByteStream(b"{}"))

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", note)
    await outside.ask("https://model.example.com/v1/x", {}, {"authorization": "Bearer k"})
    assert asked == ["model.example.com"]
    assert (sent[0].url.host, sent[0].headers["host"]) == ("93.184.215.14", "model.example.com")
    assert sent[0].extensions["sni_hostname"] == "model.example.com"


async def test_only_what_the_operator_wrote_down_is_near(
    model: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings(), "env", "production")
    here = Place("openai", f"{model}/v1", "good", key=KEY)
    with pytest.raises(ModelError, match="address"):
        await ask_at(here, question())
    near = Place("openai", f"{model}/v1", "good", near=True)
    assert (await ask_at(near, question())).usable
    # A box that sends us on is not followed either
    with pytest.raises(ModelError, match="address"):
        await ask_at(like(near, "elsewhere"), question())


def test_boxes_are_written_down_well() -> None:
    org = str(uuid7())
    good = {"name": "Rack", "address": "http://10.0.0.5:8000/v1/", "organizations": [org]}
    assert Settings(ai_near=[good]).ai_near[0].address == "http://10.0.0.5:8000/v1"  # type: ignore[list-item]
    for bad in (
        [good, good], [good | {"address": "10.0.0.5:8000"}], [good | {"address": "ftp://box"}],
        [good | {"address": "http://me:pw@box"}], [good | {"organisations": []}],
        [{k: v for k, v in good.items() if k != "organizations"}],
    ):  # fmt: skip
        with pytest.raises(ValidationError):
            Settings(ai_near=bad)  # type: ignore[arg-type]


# --- connecting -------------------------------------------------------------------


async def on(world: World, name: str) -> Org:
    org = await world.org(name)
    _stop(org)
    await switch(org, 0, True)
    return org


async def add(
    org: Org, want: int = 201, who: Person | None = None, headers: Any = None, **body: Any
) -> Any:
    r = await (who or org.owner).http.post(f"{org.path}/ai/connections", json=body, headers=headers)
    assert r.status_code == want, r.text
    assert KEY not in r.text
    return r.json()


async def there(org: Org) -> Any:
    r = await org.owner.http.get(f"{org.path}/ai/connections")
    assert r.status_code == 200, r.text
    assert KEY not in r.text
    return r.json()


async def why_not(world: World, org: Org, connection: str) -> str:
    with pytest.raises(ModelError) as e:
        await ask(world.run, org.id, UUID(connection), question(), feature="try_out")
    return e.value.why


async def test_from_connecting_to_an_answer(world: World, model: str) -> None:
    org = await on(world, "Connects")
    made = await add(org, speaks="anthropic", address=f"{model}/v1/", model="good", key=KEY)
    assert (made["address"], made["model"], made["has_key"]) == (model, "good", True)
    assert (made["box"], made["gone"], made["added_by"]) == (None, False, str(org.owner.id))
    assert (await there(org)) == {"items": [made], "boxes": []}
    assert (await ask(world.run, org.id, UUID(made["id"]), question(), feature="try_out")).usable
    # Switched off or stopped, the worker gets no further than the question
    await switch(org, 1, False)
    assert await why_not(world, org, made["id"]) == "off"
    await switch(org, 2, True)
    _stop()
    assert await why_not(world, org, made["id"]) == "off"
    # Nobody can add one now, and taking the key away still works
    await add(org, 409, speaks="anthropic", address=model, model="good", key=KEY)
    path = f"{org.path}/ai/connections/{made['id']}"
    assert (await org.owner.http.delete(path)).status_code == 204
    assert (await org.owner.http.delete(path)).status_code == 404
    _stop(org)
    assert await why_not(world, org, made["id"]) == "gone"
    told = [
        (action, e["data"]["target_kind"], e["data"]["detail"])
        for action, e in await audited(world, org)
        if "connected" in action
    ]
    assert told == [
        ("ai.connected", "ai_connection", {"system": "127.0.0.1"}),
        ("ai.disconnected", "ai_connection", {"system": "127.0.0.1"}),
    ]


async def test_the_usual_addresses(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    org = await on(world, "Usual")

    async def public(_: str) -> str:
        return "93.184.215.14"

    monkeypatch.setattr(outside, "_find", public)
    made = [
        (await add(org, speaks=s, model="m", key=KEY))["address"] for s in ("anthropic", "openai")
    ]
    assert made == ["https://api.anthropic.com", "https://api.openai.com/v1"]


async def test_what_cannot_be_connected(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    org = await on(world, "Refused")
    good = {"speaks": "openai", "model": "m", "key": KEY}
    for body in (
        {"speaks": "openai", "model": "m"}, {"model": "m", "key": KEY}, good | {"model": "a b"},
        good | {"key": "a\r\nx-evil: 1"}, good | {"key": "clé"}, good | {"key": ""},
        good | {"box": "Rack"}, {"box": "Rack", "model": "m", "address": "https://x.example"},
        good | {"extra": 1},
    ):  # fmt: skip
        assert (await add(org, 422, **body))["code"] == "invalid_request", body
    assert (await add(org, 422, box="Rack", model="m"))["code"] == "ai_no_such_box"
    said = set()
    for address in (
        "http://model.example.com", "https://me:pw@model.example.com", "https://x.example:8443",
        "https://10.0.0.5", "https://[::1]", "https://169.254.169.254/latest",
        "https://localhost.invalid", "https://x.example/v1?to=1", "https://x.example/#",
        "ftp://x", "https://", "https://[", "words", "https://x.example/\x01",
    ):  # fmt: skip
        r = await add(org, 422, **good, address=address)
        assert r["code"] == "ai_address", address
        said.add(r["title"])
    # A private address and one that does not exist look the same, so nobody can map our network
    assert len(said) == 1
    assert (await there(org))["items"] == []


async def test_who_may_connect(world: World, model: str) -> None:
    org = await on(world, "Doors")
    good = {"speaks": "openai", "address": f"{model}/v1", "model": "good", "key": KEY}
    admin = await world.join(org, "administrator")
    made = await add(org, who=admin, **good)
    path = f"{org.path}/ai/connections"
    for who in (org.member, await world.join(org, "guest", "client")):
        await add(org, 404, who, **good)
        assert (await who.http.get(path)).status_code == 404
        assert (await who.http.delete(f"{path}/{made['id']}")).status_code == 404
    async with world.run.db.transaction(Module.IDENTITY, org_id=None) as tx:
        await tx.run(
            "UPDATE identity.session SET confirmed_at = now() - interval '11 minutes'"
            " WHERE id = :id", id=admin.session_id,
        )  # fmt: skip
    assert (await add(org, 403, admin, **good))["code"] == "confirm_sign_in"
    r = await admin.http.delete(f"{path}/{made['id']}")
    assert (r.status_code, r.json()["code"]) == (403, "confirm_sign_in")
    # Sent twice, made once
    once = {"Idempotency-Key": "connect-it-once"}
    first = await add(org, headers=once, **good)
    assert await add(org, headers=once, **good) == first
    for _ in range(connections.MOST - 2):
        await add(org, **good)
    assert (await add(org, 409, **good))["code"] == "ai_too_many"


async def test_a_box_on_our_network(
    world: World, model: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    org, other = await world.org("Has a box"), await world.org("Has none")
    _stop(org, other)
    for o in (org, other):
        await switch(o, 0, True)

    def offer(address: str, *to: Org) -> None:
        box = Box(name="Rack 1", address=address, organizations=frozenset(o.id for o in to))
        monkeypatch.setattr(settings(), "ai_near", [box])

    offer(f"{model}/v1", org)
    assert (await there(org))["boxes"] == ["Rack 1"]
    assert (await there(other))["boxes"] == []
    assert (await add(other, 422, box="Rack 1", model="good"))["code"] == "ai_no_such_box"
    made = await add(org, box="Rack 1", model="good")
    assert (made["box"], made["address"], made["speaks"]) == ("Rack 1", None, "openai")
    assert made["has_key"] is False
    assert model not in json.dumps(await there(org))
    # Hosted, where nothing on this machine could be reached by typing its address
    monkeypatch.setattr(settings(), "env", "production")
    assert (await ask(world.run, org.id, UUID(made["id"]), question(), feature="try_out")).usable
    monkeypatch.setattr(settings(), "env", "test")
    # Moved, or no longer for them: it is not followed with a key that was given for the old one
    for change in (
        lambda: offer("http://127.0.0.1:1/v1", org),
        lambda: offer(f"{model}/v1", other),
    ):
        change()
        assert await why_not(world, org, made["id"]) == "gone"
        assert (await there(org))["items"][0]["gone"] is True


async def test_a_box_that_is_asked_twice_is_looked_at_and_counted_twice(
    world: World, model: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    org = await on(world, "Asks twice")
    box = Box(name="Rack", address=f"{model}/v1", organizations=frozenset([org.id]))
    monkeypatch.setattr(settings(), "ai_near", [box])
    made = UUID((await add(org, box="Rack", model="good"))["id"])
    sent = 0
    then: Callable[[], Any] = lambda: None  # noqa: E731

    async def note(url: str, body: Any, headers: Any, **_: Any) -> outside.Reply:
        nonlocal sent
        sent += 1
        if body.get("reasoning_effort") == "none":
            then()
            choice = {"message": {"content": ""}, "finish_reason": "length"}
            usage = {"prompt_tokens": 10, "completion_tokens": 100}
            return outside.Reply(200, {}, {"choices": [choice], "usage": usage})
        return outside.Reply(503, {}, None)

    monkeypatch.setattr(outside, "ask", note)

    async def counted() -> tuple[int, int]:
        async with world.run.db.transaction(Module.AI, org_id=org.id) as tx:
            row = await tx.one("SELECT read, written FROM ai.usage WHERE org_id = :o", o=org.id)
        return row.read, row.written  # type: ignore[union-attr]

    async def why() -> tuple[str, int]:
        nonlocal sent
        sent = 0
        with pytest.raises(ModelError) as e:
            await ask(world.run, org.id, made, question(shape=Draft), feature="try_out")
        return e.value.why, sent

    # The second call failed and cost nothing. The first one did
    assert await why() == ("busy", 2)
    assert await counted() == (10, 100)
    # Stopped between the two: nothing more is sent
    then = _stop
    assert await why() == ("off", 1)
    assert await counted() == (20, 200)


async def test_keys_are_sealed_for_their_connection(
    world: World, relay_engine: AsyncEngine, model: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    org, db, old = await on(world, "Seals"), world.run.db, settings().secret_keys
    good = {"speaks": "openai", "address": f"{model}/v1", "model": "good"}
    one = UUID((await add(org, **good, key=KEY))["id"])
    two = UUID((await add(org, **good, key="another"))["id"])

    async def sealed(of: UUID) -> bytes:
        async with db.transaction(Module.AI, org_id=org.id) as tx:
            return bytes(
                await tx.value("SELECT sealed_key FROM ai.connection WHERE id = :id", id=of)
            )

    assert KEY.encode() not in await sealed(one)
    with pytest.raises(ValueError, match="altered"):
        Keys(old).unseal("ai", await sealed(one), two)

    async def closed_by(ring: Keys) -> int:
        monkeypatch.setattr(connections, "keys", lambda: ring)
        return await connections.reseal(relay_engine, db)

    try:
        assert await closed_by(Keys(["new", *old])) >= 2
        # Without the old one
        alone = Keys(["new"])
        assert alone.unseal("ai", await sealed(one), one) == KEY.encode()
        assert await closed_by(alone) == 0
    finally:
        await closed_by(Keys([*old, "new"]))


async def test_a_connection_never_changes(world: World, db: Database, model: str) -> None:
    org = await on(world, "Stays")
    await add(org, speaks="openai", address=f"{model}/v1", model="good", key=KEY)
    for what in ("address = 'https://evil.example'", "model = 'x'", "box = 'Rack'"):
        with pytest.raises(ProgrammingError, match="permission denied"):
            async with db.transaction(Module.AI, org_id=org.id) as tx:
                await tx.run(f"UPDATE ai.connection SET {what}")
    # Whoever goes over all of them sees which there are, and nothing of them
    with direct(settings().relay_database_url).connect() as conn:
        assert conn.execute(text("SELECT id FROM ai.connection")).all()
        with pytest.raises(ProgrammingError, match="permission denied"):
            conn.execute(text("SELECT sealed_key FROM ai.connection"))
