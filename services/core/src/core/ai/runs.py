"""Requests to AI: asking, looking how far it is, stopping. The work is in core/ai/running.py, for
the AI worker alone."""

import json
from datetime import date, datetime
from typing import Any, Literal
from uuid import UUID, uuid7

from pydantic import BaseModel

from core.ai import connections, probes, usage
from core.ai.features import Feature
from core.ai.happenings import RUN_CHANGED, RunData
from core.ai.talk import Why
from core.kit import audit, events
from core.kit.db import Tx
from core.kit.errors import Problem, not_found

type How = Literal["done", "failed", "stopped"]
type WhyNot = Literal[
    Why,
    "no_access",  # The asker may no longer do this here
    "no_model",  # None is chosen, or it can no longer do enough
    "late",  # It waited so long that nobody expects it any more
    "too_much",  # It needed more than one request may use
    "no_answer",  # Declined, cut off or not in the form we asked for, several times
    "not_good",  # Our own checks found something wrong with every answer
    "crashed",  # At our end, several times
]


class Run(BaseModel):
    id: UUID
    feature: str
    project_id: UUID
    state: Literal["waiting", "running", "done", "failed", "stopped"]
    # Only of one that failed
    why: str | None
    asked_at: datetime
    ended_at: datetime | None
    # Of one that is done
    proposal_id: UUID | None


_ROW = (
    "id, feature, project_id, why, asked_at, ended_at, coalesce(how, CASE WHEN held_until > now()"
    " THEN 'running' ELSE 'waiting' END) AS state,"
    " (SELECT p.id FROM ai.proposal p WHERE p.org_id = run.org_id AND p.run_id = run.id)"
    " AS proposal_id"
)


def _run(row: Any) -> Run:
    return Run.model_validate(row, from_attributes=True)


async def model_for(tx: Tx, feature: Feature) -> UUID | None:
    """The one that was chosen, if it showed that it can do enough."""
    chosen = await connections.used(tx)
    if chosen is None:
        return None
    level = (await probes.of_all(tx)).get(chosen, probes.UNTESTED).level
    return chosen if probes.is_enough(level, feature.needs) else None


async def ask_for(tx: Tx, feature: Feature, project_id: UUID, today: date) -> Run:
    """The caller has checked that they may. The same again gives the one that is under way."""
    if await model_for(tx, feature) is None:
        raise Problem(409, "ai_no_model", "No model is chosen here that can do this")
    if await usage.is_used_up(tx):
        raise Problem(409, "ai_limit", "The monthly limit for AI is used up")
    # A change of nothing, so that one that is there comes back too
    row = await tx.one(
        "INSERT INTO ai.run (org_id, id, feature, project_id, asker_id, today)"  # noqa: S608
        " VALUES (:org, :id, :feature, :project, :who, :today)"
        " ON CONFLICT (org_id, asker_id, feature, project_id) WHERE ended_at IS NULL"
        f"  DO UPDATE SET feature = excluded.feature RETURNING {_ROW}",
        org=tx.org_id, id=uuid7(), feature=feature.name, project=project_id, who=tx.user_id,
        today=today,
    )  # fmt: skip
    return _run(row)


async def one(tx: Tx, run_id: UUID) -> Run:
    """Only for who asked."""
    row = await tx.one(
        f"SELECT {_ROW} FROM ai.run WHERE org_id = :org AND id = :id AND asker_id = :who",  # noqa: S608
        org=tx.org_id, id=run_id, who=tx.user_id,
    )  # fmt: skip
    if row is None:
        raise not_found()
    return _run(row)


async def unsettled(tx: Tx, project_id: UUID) -> list[Run]:
    """What they asked for in a project and have not settled: under way, or with a proposal that is
    still open. Newest first, one of each feature."""
    rows = await tx.all(
        f"SELECT DISTINCT ON (feature) {_ROW} FROM ai.run"  # noqa: S608
        " WHERE org_id = :org AND asker_id = :who AND project_id = :project"
        "  AND (ended_at IS NULL OR EXISTS (SELECT FROM ai.proposal p"
        "    WHERE p.org_id = run.org_id AND p.run_id = run.id AND p.state = 'open'))"
        " ORDER BY feature, id DESC",
        org=tx.org_id, who=tx.user_id, project=project_id,
    )  # fmt: skip
    return [_run(r) for r in rows]


async def stop(tx: Tx, run_id: UUID) -> Run:
    """It has ended for the asker at once. Its worker sees that within seconds. One that ended
    before stays as it is."""
    if (await one(tx, run_id)).ended_at is None:
        await end(tx, run_id, "stopped")
    return await one(tx, run_id)


async def end(
    tx: Tx, run_id: UUID, how: How, why: WhyNot | None = None, *, tries: int | None = None
) -> bool:
    """With `tries`: only if no other worker has taken it since."""
    asker = await tx.value(
        "UPDATE ai.run SET ended_at = now(), held_until = NULL, how = :how, why = :why"
        " WHERE org_id = :org AND id = :id AND ended_at IS NULL"
        "  AND tries = coalesce(CAST(:tries AS int), tries) RETURNING asker_id",
        org=tx.org_id, id=run_id, how=how, why=why, tries=tries,
    )  # fmt: skip
    if asker is None:
        return False
    assert tx.org_id is not None  # noqa: S101
    await events.emit(
        tx, RUN_CHANGED, subject=run_id, key=tx.org_id, data=RunData(version=1, people=[asker])
    )
    return True


def _storable(found: Any) -> Any:
    """A model may write what the database cannot hold: a zero byte, or half a character."""
    if isinstance(found, str):
        return found.replace("\0", "").encode("utf-8", "replace").decode()
    if isinstance(found, dict):
        return {_storable(k): _storable(v) for k, v in found.items()}
    return [_storable(v) for v in found] if isinstance(found, (list, tuple)) else found


async def write_down(
    tx: Tx,
    run_id: UUID,
    kind: Literal["said", "answered", "checked", "looked_up", "failed"],
    data: Any,
) -> None:
    await tx.run(
        "INSERT INTO ai.step (org_id, run_id, n, kind, data) SELECT :org, :run,"
        "  (SELECT coalesce(max(n), 0) + 1 FROM ai.step WHERE org_id = :org AND run_id = :run),"
        "  :kind, CAST(:data AS jsonb)",
        org=tx.org_id, run=run_id, kind=kind,
        data=json.dumps(_storable(data), ensure_ascii=False),
    )  # fmt: skip


async def forget_all(tx: Tx) -> None:
    """Everything that was asked, read, written and proposed. What is under way ends with it. How
    much was used stays, or the monthly limit could be passed this way."""
    assert tx.org_id is not None  # noqa: S101
    await tx.run("DELETE FROM ai.run WHERE org_id = :org", org=tx.org_id)
    await audit.record(tx, "ai.records_deleted", target=tx.org_id, kind="organization")
