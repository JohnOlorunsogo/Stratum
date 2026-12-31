"""The only way to a model. Only the AI worker may use it: tests/test_modules.py sees to that.

No transaction is open while a model thinks, which can take minutes.
"""

import asyncio
import re
import time
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import replace
from types import ModuleType
from uuid import UUID

import httpx

from core.ai import anthropic, connections, openai_style, usage
from core.ai.gate import is_on
from core.ai.talk import Answer, ModelError, Place, Question, Speaks, Tokens, Why, decide
from core.kit import outside
from core.kit.db import Module
from core.kit.runtime import Runtime

_FORMATS: dict[Speaks, ModuleType] = {"anthropic": anthropic, "openai": openai_style}
_LONGEST_WAIT = 3600
# How soon a call ends after AI is switched off, or its connection is removed
_LOOK_AGAIN = 5.0
# Refused before the model did anything, or broken at its end, which is not charged as a rule. For
# the others we cannot know, so they count
_FREE: frozenset[Why] = frozenset({"address", "key", "model", "money", "busy", "question", "down"})


async def _place(run: Runtime, org_id: UUID, connection_id: UUID) -> Place:
    if not await is_on(run, org_id):
        raise ModelError("off")
    async with run.db.transaction(Module.AI, org_id=org_id) as tx:
        return await connections.place(tx, connection_id)


async def ask(
    run: Runtime,
    org_id: UUID,
    connection_id: UUID,
    q: Question,
    *,
    feature: str,
    seconds: float = 600,
) -> Answer:
    """Asks whether AI is on before the call and again and again during it, so off ends it too.
    Everything counts toward the monthly limit, under the name of the feature. The answer always
    says what it cost: where the model does not, that is what it can have been at most."""

    async def once(at: Place, seconds: float) -> Answer:
        if at.thinks:
            # Asked again, and much may have changed since
            at = replace(await _place(run, org_id, connection_id), thinks=True)
        booked = await usage.book(run, org_id, feature, usage.at_most(q))
        if booked is None:
            raise ModelError("limit")
        try:
            answer = await _watched(run, org_id, connection_id, at, q, seconds)
        except ModelError as e:
            if e.why in _FREE:
                await usage.settle(run, org_id, booked, Tokens(0, 0))
            raise
        if answer.tokens is None:
            return replace(answer, tokens=booked.tokens)
        await usage.settle(run, org_id, booked, answer.tokens)
        return answer

    return await _twice(await _place(run, org_id, connection_id), q, seconds, once)


async def _watched(
    run: Runtime, org_id: UUID, connection_id: UUID, at: Place, q: Question, seconds: float
) -> Answer:
    call = asyncio.create_task(ask_once(at, q, seconds=seconds))
    try:
        while not (await asyncio.wait({call}, timeout=_LOOK_AGAIN))[0]:
            await _place(run, org_id, connection_id)
        return call.result()
    finally:
        call.cancel()
        await asyncio.gather(call, return_exceptions=True)


def _plain_fault(status: int) -> Why:
    match status:
        case 401 | 403:
            return "key"
        case 402:
            return "money"
        case 404:
            return "model"
        case 408 | 504:
            return "slow"
        case 429 | 503:
            return "busy"
        case _ if status < 500:
            return "question"
        case _:
            return "down"


def _wait(headers: Mapping[str, str]) -> int | None:
    said = headers.get("retry-after", "")
    # It may also be a date, or nonsense
    return min(int(said), _LONGEST_WAIT) if re.fullmatch("[0-9]{1,9}", said) else None


async def ask_at(at: Place, q: Question, *, seconds: float = 600) -> Answer:
    """Without a look at the organization, its switch or its limit: for tests."""
    return await _twice(at, q, seconds, lambda at, seconds: ask_once(at, q, seconds=seconds))


async def _twice(
    at: Place, q: Question, seconds: float, once: Callable[[Place, float], Awaitable[Answer]]
) -> Answer:
    """One call, or two where a box thought until it was cut off."""
    if not at.near or at.speaks != "openai" or not q.shape or at.thinks:
        return await once(at, seconds)
    # This one is asked not to think, and gets less room: see the format
    until = time.monotonic() + seconds
    spent = Tokens(0, 0)
    try:
        got = await once(at, seconds)
        if got.ended != "cut_off" or got.begun:
            return got
        # It thinks all the same, as some always do. So it needs the whole room
        spent = got.tokens or spent
    except ModelError as e:
        # Some boxes refuse such a question. That cost nothing and took no time
        if e.why != "question":
            raise
    got = await once(replace(at, thinks=True), max(until - time.monotonic(), 1))
    if got.tokens is None:
        return got
    return replace(
        got,
        tokens=Tokens(
            got.tokens.read + spent.read,
            got.tokens.written + spent.written,
            got.tokens.known + spent.known,
        ),
    )


async def ask_once(at: Place, q: Question, *, seconds: float) -> Answer:
    of = _FORMATS[at.speaks]
    path, headers, body = of.write(at, q)
    try:
        reply = await outside.ask(at.address + path, body, headers, near=at.near, seconds=seconds)
    except TimeoutError, httpx.TimeoutException:
        raise ModelError("slow") from None
    except outside.UnusableError:
        raise ModelError("odd") from None
    except ValueError, httpx.InvalidURL:
        raise ModelError("address") from None
    except httpx.HTTPError:
        raise ModelError("down") from None
    if reply.status >= 400:
        error = (reply.found or {}).get("error")
        why = of.fault(reply.status, error if isinstance(error, dict) else {})
        raise ModelError(
            why or _plain_fault(reply.status), status=reply.status, wait=_wait(reply.headers)
        )
    if reply.found is None:
        raise ModelError("odd", status=reply.status)
    return decide(of.read(reply.found, q), q.shape)
