"""What the models used, in tokens, and the monthly limit that an organization sets.

Before a call, what it may use at most is booked. Afterwards that is put right. So many calls at
once cannot pass the limit together, and one whose worker died still counts.
"""

import json
from dataclasses import dataclass
from datetime import date
from uuid import UUID

from pydantic import BaseModel

from core.ai.talk import Answer, Question, Results, Said, Tokens, schema
from core.kit.db import Module, Tx
from core.kit.runtime import Runtime

# What a picture counts, about
_PICTURE = 1600
_MONTH = "date_trunc('month', now() AT TIME ZONE 'UTC')::date"


class Used(BaseModel):
    feature: str
    calls: int
    read: int
    written: int


class Month(BaseModel):
    # Its first day, by UTC
    month: date
    total: int
    features: list[Used]


class Usage(BaseModel):
    monthly_limit: int
    # Newest first. One in which nothing was used is left out
    months: list[Month]


@dataclass(frozen=True)
class Booked:
    month: date
    feature: str
    tokens: Tokens


def _size(text: str) -> int:
    # A model may have written half a character, which has no bytes
    return len(text.encode("utf-8", "replace"))


def at_most(q: Question) -> Tokens:
    """Rather too much than too little: three bytes to a token. Counted in letters it would be too
    little for Japanese and others, where one letter is about one token."""
    size = _size(q.rules)
    pictures = 0
    for t in q.turns:
        match t:
            case Said():
                size += _size(t.text)
                pictures += len(t.pictures)
            case Answer():
                size += _size(json.dumps(t.turn, ensure_ascii=False))
            case Results():
                size += sum(_size(r.text) for r in t.of)
    for tool in q.tools:
        size += len(tool.name) + len(tool.about) + len(json.dumps(schema(tool.takes)))
    if q.shape:
        size += len(json.dumps(schema(q.shape)))
    return Tokens(read=size // 3 + 1 + pictures * _PICTURE, written=q.most)


async def _left(tx: Tx) -> int:
    left: int = await tx.value(
        "SELECT coalesce((SELECT monthly_limit FROM ai.setting WHERE org_id = :org), 0)"  # noqa: S608
        " - coalesce((SELECT sum(read + written) FROM ai.usage WHERE org_id = :org"
        f"   AND month = {_MONTH}), 0)::bigint",
        org=tx.org_id,
    )
    return left


async def is_used_up(tx: Tx) -> bool:
    return await _left(tx) <= 0


async def book(run: Runtime, org_id: UUID, feature: str, tokens: Tokens) -> Booked | None:
    """None: that would pass the limit."""
    async with run.db.transaction(Module.AI, org_id=org_id) as tx:
        # Two at once would each find the same room
        await tx.run("SELECT pg_advisory_xact_lock(hashtextextended(:o, 50))", o=str(org_id))
        if await _left(tx) < tokens.read + tokens.written:
            return None
        month = await tx.value(
            "INSERT INTO ai.usage AS u (org_id, month, feature, calls, read, written)"  # noqa: S608
            f" VALUES (:org, {_MONTH}, :feature, 1, :read, :written)"
            " ON CONFLICT (org_id, month, feature) DO UPDATE SET calls = u.calls + 1,"
            "  read = u.read + excluded.read, written = u.written + excluded.written"
            " RETURNING month",
            org=org_id, feature=feature, read=tokens.read, written=tokens.written,
        )  # fmt: skip
    return Booked(month, feature, tokens)


async def settle(run: Runtime, org_id: UUID, booked: Booked, tokens: Tokens) -> None:
    """What it really was, in the month in which it began."""
    async with run.db.transaction(Module.AI, org_id=org_id) as tx:
        await tx.run(
            "UPDATE ai.usage SET read = read + :read, written = written + :written"
            " WHERE org_id = :org AND month = :month AND feature = :feature",
            org=org_id, month=booked.month, feature=booked.feature,
            read=tokens.read - booked.tokens.read,
            written=tokens.written - booked.tokens.written,
        )  # fmt: skip


async def of_months(tx: Tx, monthly_limit: int) -> Usage:
    """This one and the eleven before it."""
    rows = await tx.all(
        "SELECT month, feature, calls, read, written FROM ai.usage WHERE org_id = :org"  # noqa: S608
        f" AND month > {_MONTH} - interval '12 months' ORDER BY month DESC, feature",
        org=tx.org_id,
    )
    months: dict[date, Month] = {}
    for r in rows:
        m = months.setdefault(r.month, Month(month=r.month, total=0, features=[]))
        m.total += r.read + r.written
        m.features.append(Used.model_validate(r, from_attributes=True))
    return Usage(monthly_limit=monthly_limit, months=list(months.values()))
