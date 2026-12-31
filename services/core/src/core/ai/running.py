"""Does what people asked of AI. Only the AI worker does this.

One request is one conversation with a model: the facts, some looking up, an answer in a fixed
form. Our sensors look at the answer, and one that passes becomes a proposal. All the while it is
looked at whether it may still go on: the switch, our stop, the person's place in the organization,
their right in the project, and whether they stopped it.

A worker that dies leaves its request to the next one, which begins it anew: facts may have changed
since, and half a conversation is worth little.
"""

import asyncio
import contextlib
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import date
from functools import partial
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ValidationError
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from core.ai import proposals, runs, sensors, setting, usage
from core.ai.asking import ask
from core.ai.facts import WRITING, Facts, with_places
from core.ai.features import Feature, Scope
from core.ai.gate import is_on
from core.ai.offer import FEATURES
from core.ai.runs import WhyNot
from core.ai.talk import Answer, Call, ModelError, Question, Result, Results, Said, Turn
from core.identity.public import acting_for, names
from core.kit.db import Module, Tx
from core.kit.errors import Problem
from core.kit.logs import current_org, log
from core.kit.runtime import Runtime
from core.work.public import project_people

# One of them from beginning to end, once a worker has it
_SECONDS = 120.0
_LOOKUPS = 12
# How often another answer is asked for, whatever was wrong with the ones before. The same for a
# model that is busy or down
_AGAIN = 2
_TRIES = 3
# Of one organization at the same time
_AT_ONCE = 2
# Whoever works on one says so this often. After `_HELD` seconds of silence another may take it
_LOOK_AGAIN = 5.0
_HELD = 30
# Nobody waits longer than this in front of a screen
_EXPECTED = "interval '10 minutes'"
# What one look-up may add to the conversation, in characters
_LONGEST = 20_000


class _OverError(Exception):
    def __init__(self, why: WhyNot) -> None:
        super().__init__(why)
        self.why = why


class _LostError(Exception):
    """It ended meanwhile, was deleted, or another worker has it."""


@dataclass
class _Work:
    """A request that this worker has."""

    run: Runtime
    org_id: UUID
    id: UUID
    tries: int
    feature: Feature
    asker_id: UUID
    project_id: UUID
    today: date
    spent: int
    until: float
    connection_id: UUID | None = None
    lookups: int = 0

    @contextlib.asynccontextmanager
    async def ours(self) -> AsyncIterator[Tx]:
        """To write something down, as long as it is ours."""
        async with self.run.db.transaction(Module.AI, org_id=self.org_id) as tx:
            if not await tx.value(
                "SELECT true FROM ai.run WHERE org_id = :org AND id = :id AND tries = :tries"
                " AND ended_at IS NULL FOR UPDATE",
                org=self.org_id, id=self.id, tries=self.tries,
            ):  # fmt: skip
                raise _LostError
            yield tx

    @property
    def left(self) -> float:
        return self.until - time.monotonic()


async def _take(engine: AsyncEngine) -> tuple[UUID, UUID, int, bool] | None:
    """The one that waits longest, first of those organizations that have the fewest at work."""
    async with engine.begin() as conn:
        # Look before locking: this runs several times a second
        if not await conn.scalar(
            text(
                "SELECT EXISTS (SELECT FROM ai.run WHERE ended_at IS NULL AND next_try <= now()"
                " AND coalesce(held_until, '-infinity') < now())"
            )
        ):
            return None
        # Two at once would count the same ones at work
        await conn.execute(text("SELECT pg_advisory_xact_lock(50, 1)"))
        row = (
            await conn.execute(
                text(
                    # By itself, or it may be looked for again for each row, and another one found
                    "WITH next AS MATERIALIZED ("  # noqa: S608
                    "  SELECT r.org_id, r.id FROM ai.run r CROSS JOIN LATERAL ("
                    "    SELECT count(*) AS n FROM ai.run o WHERE o.org_id = r.org_id"
                    "     AND o.ended_at IS NULL AND o.held_until > now()) at_work"
                    "  WHERE r.ended_at IS NULL AND r.next_try <= now()"
                    "   AND coalesce(r.held_until, '-infinity') < now() AND at_work.n < :most"
                    "  ORDER BY at_work.n, r.next_try LIMIT 1 FOR UPDATE OF r SKIP LOCKED)"
                    f" UPDATE ai.run r SET held_until = now() + interval '{_HELD} s',"
                    " tries = r.tries + 1 FROM next WHERE r.org_id = next.org_id AND r.id = next.id"
                    " RETURNING r.org_id, r.id, r.tries,"
                    f"  r.asked_at < now() - {_EXPECTED} AS late"
                ),
                {"most": _AT_ONCE},
            )
        ).one_or_none()
    return (row.org_id, row.id, row.tries, row.late) if row else None


async def run_next(engine: AsyncEngine, run: Runtime) -> int:
    """A job. Does one request, and says whether there was one."""
    taken = await _take(engine)
    if taken is None:
        return 0
    before = current_org.set(taken[0])
    try:
        await _one(run, *taken)
    finally:
        current_org.reset(before)
    return 1


async def _one(run: Runtime, org_id: UUID, run_id: UUID, tries: int, late: bool) -> None:
    began = time.monotonic()
    why: WhyNot | None = None
    try:
        if tries > _TRIES:
            raise _OverError("crashed")
        if late:
            raise _OverError("late")
        await _do(await _begin(run, org_id, run_id, tries))
    except _OverError as e:
        why = e.why
        await _fail(run, org_id, run_id, tries, why)
    except _LostError:
        why = None
    except asyncio.CancelledError:
        # We are told to stop, for an update perhaps. The next worker need not wait to take it
        await _let_go(run, org_id, run_id, tries, seconds=0, counts=False)
        raise
    except Exception:
        log.exception("a request to AI was interrupted", extra={"run": str(run_id), "try": tries})
        if tries < _TRIES:
            await _let_go(run, org_id, run_id, tries, seconds=5 ** (tries - 1), counts=True)
        else:
            await _fail(run, org_id, run_id, tries, "crashed")
        return
    # Never what was asked or answered
    log.info(
        "a request to AI ended",
        extra={"run": str(run_id), "why": why, "secs": round(time.monotonic() - began, 1)},
    )


async def _fail(run: Runtime, org_id: UUID, run_id: UUID, tries: int, why: WhyNot) -> None:
    async with run.db.transaction(Module.AI, org_id=org_id) as tx:
        ended = await runs.end(tx, run_id, "failed", why, tries=tries)
        if ended and why == "off" and not await setting.is_on_for_sure(tx):
            # Switched off, which deletes what nobody used. This one was still at it then. Not so
            # when the operators stopped it: they may have to look into what happened
            await proposals.forget_steps(tx, run_id)


async def _let_go(
    run: Runtime, org_id: UUID, run_id: UUID, tries: int, *, seconds: int, counts: bool
) -> None:
    async with run.db.transaction(Module.AI, org_id=org_id) as tx:
        await tx.run(
            "UPDATE ai.run SET held_until = NULL, tries = tries - :less,"
            " next_try = now() + make_interval(secs => :wait)"
            " WHERE org_id = :org AND id = :id AND tries = :tries AND ended_at IS NULL",
            less=0 if counts else 1, wait=seconds, org=org_id, id=run_id, tries=tries,
        )  # fmt: skip


async def _begin(run: Runtime, org_id: UUID, run_id: UUID, tries: int) -> _Work:
    async with run.db.transaction(Module.AI, org_id=org_id) as tx:
        r = await tx.one(
            "SELECT feature, asker_id, project_id, today, tokens_read + tokens_written AS spent"
            " FROM ai.run WHERE org_id = :org AND id = :id AND tries = :tries"
            " AND ended_at IS NULL",
            org=org_id, id=run_id, tries=tries,
        )  # fmt: skip
    if r is None:
        raise _LostError
    feature = FEATURES.get(r.feature)
    if feature is None:
        # It was there when they asked. An older version runs again
        raise _OverError("no_access")
    until = time.monotonic() + _SECONDS
    return _Work(
        run, org_id, run_id, tries, feature, r.asker_id, r.project_id, r.today, int(r.spent), until
    )  # fmt: skip


async def _let_in(w: _Work) -> Scope:
    """All that was checked when they asked, as it is now."""
    if not await is_on(w.run, w.org_id):
        raise _OverError("off")
    org = await acting_for(w.run, w.org_id, w.asker_id)
    if org is None:
        raise _OverError("no_access")
    try:
        await w.feature.may(w.run, org, w.project_id)
    except Problem as e:
        # Whether they may is not known. That is for the next try
        if e.status >= 500:
            raise
        raise _OverError("no_access") from None
    return Scope(w.run, org, w.project_id, w.today)


async def _watch(w: _Work, scope: Scope) -> None:
    """Never ends by itself: it raises as soon as the request may not go on."""
    while True:
        await asyncio.sleep(_LOOK_AGAIN)
        async with w.ours() as tx:
            await tx.run(
                "UPDATE ai.run SET held_until = now() + make_interval(secs => :held)"
                " WHERE org_id = :org AND id = :id",
                held=_HELD, org=w.org_id, id=w.id,
            )  # fmt: skip
        scope.org = (await _let_in(w)).org


async def _do(w: _Work) -> None:
    scope = await _let_in(w)
    async with w.ours() as tx:
        w.connection_id = await runs.model_for(tx, w.feature)
        if w.connection_id is None:
            raise _OverError("no_model")
        await tx.run(
            "UPDATE ai.run SET connection_id = :of WHERE org_id = :org AND id = :id",
            of=w.connection_id, org=w.org_id, id=w.id,
        )  # fmt: skip
    both = [asyncio.create_task(_talk(w, scope)), asyncio.create_task(_watch(w, scope))]
    try:
        done, _ = await asyncio.wait(both, timeout=w.left, return_when=asyncio.FIRST_COMPLETED)
        if not done:
            raise _OverError("slow")
        # If both are done, the one that says it may not go on counts
        for task in reversed(both):
            if task in done:
                await task
    finally:
        for task in both:
            task.cancel()
        await asyncio.gather(*both, return_exceptions=True)


async def _talk(w: _Work, scope: Scope) -> None:
    f = w.feature
    brief, facts = await f.prepare(scope), Facts()
    rules, first = f"{f.rules}\n\n{WRITING}", f"{brief.task}\n\n{facts.add(brief.facts)}"
    async with w.ours() as tx:
        await runs.write_down(
            tx, w.id, "said", {"rules": rules, "text": first, "facts": facts.kept()}
        )
    if brief.known is not None:
        await _propose(w, brief.known, facts)
        return
    turns: list[Turn] = [Said(first)]
    again = 0
    tools = tuple(t.tool for t in f.lookups)
    while True:
        got = await _answer(w, Question(rules, tuple(turns), f.answer_tokens, tools, f.shape))
        if got.ended == "tools":
            if w.lookups >= _LOOKUPS:
                # It was told that there are no more
                raise _OverError("too_much")
            turns += [got, await _look_up(w, scope, facts, got.calls)]
            continue
        again += 1
        if got.shaped is None:
            # Nothing of it can be built on, so the same is asked again
            if again > _AGAIN:
                raise _OverError("no_answer")
            continue
        draft = with_places(got.shaped, facts.of)
        faults = await sensors.check(draft, facts.of, partial(f.sees, scope), await _people(scope))
        if not faults:
            await _propose(w, draft, facts)
            return
        said = sensors.told(faults)
        async with w.ours() as tx:
            await runs.write_down(tx, w.id, "checked", {"text": said})
        # Which of them, for whoever looks after this. Never what was written
        log.info(
            "an answer of AI did not pass",
            extra={"run": str(w.id), "sensors": sorted({x.sensor for x in faults})},
        )
        if again > _AGAIN:
            raise _OverError("not_good")
        turns += [got, Said(said)]


async def _people(scope: Scope) -> list[str]:
    """The names of all who work on the project, its clients too. Only for our check: the model
    never hears them from us."""
    run, org_id = scope.run, scope.org.org_id
    ids = await project_people(run, org_id, scope.project_id)
    return list((await names(run, org_id, ids)).values())


async def _propose(w: _Work, draft: BaseModel, facts: Facts) -> None:
    async with w.ours() as tx:
        # Whoever switches it off right now ends what is open, and would miss this one
        if not await setting.is_on_for_sure(tx):
            raise _OverError("off")
        await proposals.save(tx, w.id, draft, facts)
        await runs.end(tx, w.id, "done", tries=w.tries)


async def _answer(w: _Work, q: Question) -> Answer:
    """Of the model, with patience for one that is busy. What it used is counted either way."""
    assert w.connection_id is not None  # noqa: S101
    failed = 0
    while True:
        most = usage.at_most(q)
        if w.spent + most.read + most.written > w.feature.all_tokens:
            raise _OverError("too_much")
        try:
            got = await ask(
                w.run, w.org_id, w.connection_id, q, feature=w.feature.name, seconds=max(w.left, 1)
            )
        except ModelError as e:
            async with w.ours() as tx:
                await runs.write_down(tx, w.id, "failed", {"why": e.why, "status": e.status})
            failed += 1
            wait = 3 * failed if e.wait is None else e.wait
            if e.why not in ("busy", "down") or failed > _AGAIN or wait >= w.left:
                raise _OverError(e.why) from None
            await asyncio.sleep(wait)
            continue
        assert got.tokens is not None  # noqa: S101
        w.spent += got.tokens.read + got.tokens.written
        async with w.ours() as tx:
            await tx.run(
                "UPDATE ai.run SET tokens_read = tokens_read + :read,"
                " tokens_written = tokens_written + :written WHERE org_id = :org AND id = :id",
                read=got.tokens.read, written=got.tokens.written, org=w.org_id, id=w.id,
            )  # fmt: skip
            calls = [{"name": c.name, "arguments": c.arguments} for c in got.calls]
            await runs.write_down(
                tx, w.id, "answered", {"ended": got.ended, "text": got.text, "calls": calls}
            )
        return got


async def _look_up(w: _Work, scope: Scope, facts: Facts, calls: tuple[Call, ...]) -> Results:
    found: list[Result] = []
    before = set(facts.of)
    for call in calls:
        if w.lookups >= _LOOKUPS:
            said = "There are no more look-ups. Answer with what you have."
            found.append(Result(call.id, said, failed=True))
            continue
        w.lookups += 1
        found.append(await _find(w.feature, scope, facts, call))
    async with w.ours() as tx:
        await tx.run(
            "UPDATE ai.run SET lookups = lookups + :n WHERE org_id = :org AND id = :id",
            n=len(calls), org=w.org_id, id=w.id,
        )  # fmt: skip
        data: list[dict[str, Any]] = [{"text": r.text, "failed": r.failed} for r in found]
        new = facts.kept(set(facts.of) - before)
        await runs.write_down(tx, w.id, "looked_up", {"found": data, "facts": new})
    return Results(tuple(found))


async def _find(feature: Feature, scope: Scope, facts: Facts, call: Call) -> Result:
    """What is not there and what the asker may not see sound the same."""
    lookup = next((t for t in feature.lookups if t.tool.name == call.name), None)
    if lookup is None:
        return Result(call.id, "There is no such tool.", failed=True)
    try:
        wanted = lookup.tool.takes.model_validate(call.arguments)
    except ValidationError:
        return Result(call.id, "The tool does not take these arguments.", failed=True)
    try:
        found = await lookup.find(scope, wanted)
    except Problem as e:
        if e.status >= 500:
            raise
        found = ()
    if not found:
        return Result(call.id, "Nothing found.", failed=True)
    return Result(call.id, facts.add(found, most=_LONGEST))


async def forget_old(engine: AsyncEngine) -> int:
    """A job. After 30 days only counts are left: not what was read, written and proposed, nor who
    asked. A proposal that is still open has ended then."""
    async with engine.begin() as conn:
        old = (
            await conn.execute(
                text(
                    "UPDATE ai.run SET asker_id = NULL WHERE (org_id, id) IN (SELECT org_id, id"
                    "  FROM ai.run WHERE asker_id IS NOT NULL"
                    "   AND ended_at < now() - interval '30 days' LIMIT 500)"
                    " RETURNING org_id, id"
                )
            )
        ).all()
        if old:
            for what in (
                "DELETE FROM ai.step",
                "UPDATE ai.proposal SET draft = NULL, facts = NULL,"
                " state = CASE state WHEN 'open' THEN 'ended' ELSE state END,"
                " settled_at = coalesce(settled_at, now())",
            ):
                await conn.execute(
                    text(
                        f"{what} WHERE (org_id, run_id) IN"  # noqa: S608
                        " (SELECT * FROM unnest(CAST(:orgs AS uuid[]), CAST(:ids AS uuid[])))"
                    ),
                    {"orgs": [r.org_id for r in old], "ids": [r.id for r in old]},
                )
    return len(old)
