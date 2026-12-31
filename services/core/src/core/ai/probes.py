"""What we know of each connected model: which tests wait, and what the last ones found.

The tests themselves are in core/ai/probing.py, for the AI worker alone.
"""

from collections.abc import Mapping
from datetime import datetime
from typing import Any, Literal
from uuid import UUID, uuid7

from pydantic import BaseModel

from core.ai.talk import Why
from core.kit.db import Tx

type Found = Literal["yes", "no", "slow"]
type Level = Literal["not_enough", "basic", "full", "pictures"]
type Reason = Literal["added", "nightly", "asked"]

# In tokens, with the room for an answer
SHORT, LONG = 16_000, 64_000


class Checks(BaseModel):
    """Null: not tried, because it can do too little without what came before."""

    shape: Found | None = None
    memory: Found | None = None
    tools: Found | None = None
    long_memory: Found | None = None
    pictures: Found | None = None


class ModelTest(BaseModel):
    # One waits or runs. What stands here is from the one before
    testing: bool
    # Null until a test got to the end
    level: Level | None
    checks: Checks
    tested_at: datetime | None
    # For people, in words
    explanation: str
    # Why the newest test could not be made. The level is then from an earlier one
    trouble: str | None


_TROUBLE: Mapping[Why, str] = {
    "off": "AI was switched off during the test.",
    "limit": "The monthly limit for AI is used up. Raise it, or wait for the next month.",
    "gone": "The box is no longer offered to your organization. Ask whoever runs the server.",
    "address": "The address leads somewhere we do not go: into a private network, or on to another"
    " address.",
    "key": "The key was refused. It may be mistyped, ended, or not allowed to use this model.",
    "model": "Nothing answers under this address and model name. Check how both are written.",
    "money": "The account at the provider has no credit left, or reached its spending limit.",
    "busy": "The model was too busy to answer, several times in a row.",
    "question": "The model refused even a simple question. It may not be made for conversation.",
    "slow": "The model did not answer in time.",
    "down": "The model could not be reached, or failed at its end.",
    "odd": "Something answers there, but not in the format that was chosen.",
}  # fmt: skip


_LEVELS: tuple[Level, ...] = ("not_enough", "basic", "full", "pictures")


def is_enough(level: Level | None, needed: Level) -> bool:
    return level is not None and _LEVELS.index(level) >= _LEVELS.index(needed)


def level_of(c: Checks) -> Level:
    if (c.shape, c.memory) != ("yes", "yes"):
        return "not_enough"
    if (c.tools, c.long_memory) != ("yes", "yes"):
        return "basic"
    return "pictures" if c.pictures == "yes" else "full"


def explain(c: Checks) -> str:
    """What it means for the person who connected it, and what they can do."""
    match level_of(c):
        case "not_enough" if c.shape == "slow":
            return (
                "Too slow to be useful: a short question with a short answer took longer than two"
                " minutes. Try a smaller model, or a faster computer."
            )
        case "not_enough" if c.shape != "yes":
            return (
                "It does not keep to the form that we ask an answer to have, so what it writes"
                " cannot be checked. Try a newer or a larger model."
            )
        case "not_enough" if c.memory == "slow":
            return (
                "Too slow with longer texts: about 20 pages took longer than two minutes. Try a"
                " smaller model, or a faster computer."
            )
        case "not_enough":
            return (
                "It forgets the beginning of a longer text. We gave it about 20 pages, and it did"
                " not know what stood at the start. On a model box this is often only a setting:"
                f" its context length has to be {SHORT:,} tokens or more, better {LONG:,}."
            )
        case "basic":
            missing = []
            if c.tools != "yes":
                missing.append("it does not reliably look things up when it is offered a way to")
            elif c.long_memory == "slow":
                missing.append("a long text of about 80 pages took longer than two minutes")
            else:
                missing.append(
                    "it forgets the beginning of a long text of about 80 pages. On a model box, a"
                    f" context length of {LONG:,} tokens or more may solve that"
                )
            return f"Good for drafts and summaries. Not for more, because {missing[0]}."
        case "full":
            return "Good for everything except reading pictures."
        case "pictures":
            return "Good for everything, also for reading pictures."


async def ask_for(tx: Tx, connection_id: UUID, why: Reason) -> None:
    """One that waits already is enough. Whoever asks for it by hand need not wait for a retry."""
    await tx.run(
        "INSERT INTO ai.probe (org_id, id, connection_id, why) VALUES (:org, :id, :of, :why)"
        " ON CONFLICT (org_id, connection_id) WHERE ended_at IS NULL"
        "  DO UPDATE SET next_try = now() WHERE excluded.why = 'asked'",
        org=tx.org_id, id=uuid7(), of=connection_id, why=why,
    )  # fmt: skip


def _checks(row: Any) -> Checks:
    return Checks.model_validate(row, from_attributes=True) if row else Checks()


async def last_verdict(tx: Tx, connection_id: UUID) -> tuple[Checks, datetime | None]:
    """What the last test that got to the end found, and when it last tried the long text."""
    row = await tx.one(
        "SELECT * FROM ai.probe WHERE org_id = :org AND connection_id = :of AND level IS NOT NULL"
        " ORDER BY id DESC LIMIT 1",
        org=tx.org_id, of=connection_id,
    )  # fmt: skip
    return _checks(row), row.long_at if row else None


async def of_all(tx: Tx) -> dict[UUID, ModelTest]:
    """By connection. One without any test is left out."""
    rows = await tx.all(
        "SELECT DISTINCT ON (connection_id, kind) *, CASE WHEN ended_at IS NULL THEN 'waiting'"
        "   WHEN level IS NULL THEN 'failed' ELSE 'found' END AS kind"
        " FROM ai.probe WHERE org_id = :org ORDER BY connection_id, kind, id DESC",
        org=tx.org_id,
    )
    by: dict[UUID, dict[str, Any]] = {}
    for r in rows:
        by.setdefault(r.connection_id, {})[r.kind] = r
    return {of: _view(**kinds) for of, kinds in by.items()}


def _view(waiting: Any = None, found: Any = None, failed: Any = None) -> ModelTest:
    if failed and found and failed.id < found.id:
        failed = None
    checks = _checks(found)
    return ModelTest(
        testing=waiting is not None,
        level=found.level if found else None,
        checks=checks,
        tested_at=found.ended_at if found else None,
        explanation=explain(checks) if found else "Not tested yet.",
        trouble=_TROUBLE[failed.failed] if failed else None,
    )


UNTESTED = _view()
