"""What AI proposes. It changes nothing: a person takes or refuses it, and only who asked sees it.

It is kept with the facts it rests on, as they were. Each time it is opened, we look which of them
this person may still see, and leave out every sentence that rests on another.
"""

import json
from collections.abc import Mapping
from datetime import datetime
from typing import Any, Literal, cast
from uuid import UUID, uuid7

from pydantic import BaseModel

from core.ai import facts as facts_
from core.ai.facts import Fact, Facts
from core.ai.features import FEATURES, Scope
from core.ai.happenings import RUN_CHANGED, RunData
from core.identity.public import OrgContext
from core.kit import events
from core.kit.db import Module, Tx
from core.kit.errors import Problem, not_found
from core.kit.runtime import Runtime

type ProposalState = Literal["open", "taken", "refused", "ended"]
type WhyRefused = Literal[
    "wrong",  # Something in it is not so
    "incomplete",  # What matters is missing
    "wording",
    "not_needed",
]


class ProposedSentence(BaseModel):
    # Which part of the draft it belongs to
    part: str
    text: str
    # Ids from `sources`
    sources: list[str]


class ProposalSource(BaseModel):
    """What a sentence rests on: a record, and what we said about it."""

    id: str
    kind: str
    record_id: UUID
    text: str


class Proposal(BaseModel):
    id: UUID
    run_id: UUID
    feature: str
    project_id: UUID
    state: ProposalState
    made_at: datetime
    settled_at: datetime | None
    # None at all: there was nothing to report, unless some were left out
    sentences: list[ProposedSentence]
    sources: list[ProposalSource]
    # So many rest on something that this person may no longer see, or that is gone
    left_out: int


async def save(tx: Tx, run_id: UUID, draft: BaseModel, facts: Facts) -> None:
    """Only what the draft rests on is kept with it."""
    kept = [
        {"part": p.part, "text": p.sentence.text, "sources": facts_.rests_on(p.sentence)}
        for p in facts_.sentences(draft)
    ]
    named = {id for s in kept for id in s["sources"]}
    await tx.run(
        "INSERT INTO ai.proposal (org_id, id, run_id, draft, facts)"
        " VALUES (:org, :id, :run, CAST(:draft AS jsonb), CAST(:facts AS jsonb))",
        org=tx.org_id, id=uuid7(), run=run_id, draft=json.dumps(kept, ensure_ascii=False),
        facts=json.dumps(
            {id: f.model_dump(mode="json") for id, f in facts.of.items() if id in named},
            ensure_ascii=False,
        ),
    )  # fmt: skip


async def _row(tx: Tx, proposal_id: UUID, *, lock: bool = False) -> Any:
    """Only for who asked."""
    row = await tx.one(
        "SELECT p.id, p.run_id, r.feature, r.project_id, p.state, p.made_at, p.settled_at, p.draft,"  # noqa: S608
        "       p.facts FROM ai.proposal p JOIN ai.run r ON r.org_id = p.org_id AND r.id = p.run_id"
        " WHERE p.org_id = :org AND p.id = :id AND r.asker_id = :who"
        f"{' FOR UPDATE OF p' if lock else ''}",
        org=tx.org_id, id=proposal_id, who=tx.user_id,
    )  # fmt: skip
    if row is None:
        raise not_found()
    return row


async def opened(run: Runtime, org: OrgContext, proposal_id: UUID) -> Proposal:
    """What this person may see of it now. They must still be allowed to do what it prepares."""
    async with run.db.transaction(Module.AI, org_id=org.org_id, user_id=org.user_id) as tx:
        row = await _row(tx, proposal_id)
    feature = FEATURES.get(row.feature)
    if feature is None:
        # From a version that could do more
        raise not_found()
    await feature.may(run, org, row.project_id)
    facts = {id: Fact.model_validate(f) for id, f in (row.facts or {}).items()}
    rests_on = {f.source for f in facts.values()}
    scope = Scope(run, org, row.project_id)
    seen = set(await feature.sees(scope, rests_on)) if rests_on else set()
    return _view(row, facts, {id for id, f in facts.items() if f.source in seen})


def _view(row: Any, facts: Mapping[str, Fact], seen: set[str]) -> Proposal:
    kept = [s for s in row.draft or [] if set(s["sources"]) <= seen]
    # Nor does it show what only the sentences rest on that were left out
    named = {id for s in kept for id in s["sources"]}
    return Proposal(
        id=row.id, run_id=row.run_id, feature=row.feature, project_id=row.project_id,
        state=row.state, made_at=row.made_at, settled_at=row.settled_at,
        sentences=[
            ProposedSentence(
                part=s["part"], text=facts_.filled(s["text"], facts), sources=s["sources"]
            )
            for s in kept
        ],
        sources=[
            ProposalSource(id=id, kind=f.kind, record_id=f.of, text=f.told())
            for id, f in facts.items() if id in named
        ],
        left_out=len(row.draft or []) - len(kept),
    )  # fmt: skip


async def settle(
    tx: Tx, proposal_id: UUID, to: Literal["taken", "refused"], reason: WhyRefused | None = None
) -> datetime:
    """The same again changes nothing. Something else than before is refused."""
    row = await _row(tx, proposal_id, lock=True)
    if row.state == to:
        return cast(datetime, row.settled_at)
    if row.state != "open":
        raise Problem(409, "ai_settled", "This proposal is no longer open", state=row.state)
    at = await tx.value(
        "UPDATE ai.proposal SET state = :to, settled_at = now(), reason = :reason"
        " WHERE org_id = :org AND id = :id RETURNING settled_at",
        to=to, reason=reason, org=tx.org_id, id=proposal_id,
    )  # fmt: skip
    assert tx.org_id is not None  # noqa: S101
    assert tx.user_id is not None  # noqa: S101
    # Their other screens still show it as open
    await events.emit(
        tx, RUN_CHANGED, subject=row.run_id, key=tx.org_id,
        data=RunData(version=1, changed=["proposal"], people=[tx.user_id]),
    )  # fmt: skip
    return cast(datetime, at)


async def end_open(tx: Tx) -> None:
    """All of the organization, with what is in them. Nobody decides about them any more."""
    await tx.run(
        "UPDATE ai.proposal SET state = 'ended', settled_at = now(), draft = NULL, facts = NULL"
        " WHERE org_id = :org AND state = 'open'",
        org=tx.org_id,
    )
