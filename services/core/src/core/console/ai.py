"""The one stop for all of AI, and the organizations that may use it all the same."""

from datetime import datetime
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel

from core.console.organizations import Why
from core.console.staff import Me
from core.console.store import Do, Kept
from core.kit.errors import Problem, not_found

router = APIRouter(prefix="/api", tags=["ai"])


class LetIn(BaseModel):
    id: UUID
    name: str


class AiStop(BaseModel):
    stopped: bool
    # Those that may use it although it is stopped
    let_in: list[LetIn]
    changed_at: datetime


async def _held(do: Do) -> bool:
    """One operator at a time, so that nobody opens again what another is stopping."""
    row = await do.one("SELECT stopped FROM ai.stop FOR UPDATE")
    assert row is not None  # noqa: S101
    return bool(row.stopped)


@router.get("/ai", operation_id="getAiStop")
async def read(_: Me, store: Kept) -> AiStop:
    async with store.begin() as do:
        now = await do.one("SELECT stopped, changed_at FROM ai.stop")
        assert now is not None  # noqa: S101
        let_in = await do.all(
            "SELECT o.id, o.name FROM ai.stop s JOIN identity.organization o"
            " ON o.id = ANY(s.let_in) ORDER BY o.name, o.id"
        )
    return AiStop(
        stopped=now.stopped, changed_at=now.changed_at,
        let_in=[LetIn.model_validate(r, from_attributes=True) for r in let_in],
    )  # fmt: skip


@router.post("/ai/stop", operation_id="stopAi", status_code=204)
async def stop(body: Why, me: Me, store: Kept) -> None:
    """For everyone, also those that were let in. It counts from the next call to a model."""
    async with store.begin() as do:
        await _held(do)
        before = await do.one("SELECT let_in FROM ai.stop")
        assert before is not None  # noqa: S101
        await do.write_down(me.id, "ai.stop", reason=body.reason, were_in=before.let_in)
        await do.run("UPDATE ai.stop SET stopped = true, let_in = '{}', changed_at = now()")


@router.post("/ai/open", operation_id="openAi", status_code=204)
async def open_to_all(body: Why, me: Me, store: Kept) -> None:
    """Each organization still has to switch it on, and needs a plan that includes it."""
    async with store.begin() as do:
        await _held(do)
        await do.write_down(me.id, "ai.open", reason=body.reason)
        await do.run("UPDATE ai.stop SET stopped = false, let_in = '{}', changed_at = now()")


async def _one(do: Do, org_id: UUID) -> None:
    if not await _held(do):
        raise Problem(409, "ai_open", "AI is open to everyone. Stop it first")
    if not await do.one("SELECT 1 FROM identity.organization WHERE id = :id", id=org_id):
        raise not_found()


@router.post("/organizations/{org_id}/ai/let-in", operation_id="letIntoAi", status_code=204)
async def let_in(org_id: UUID, body: Why, me: Me, store: Kept) -> None:
    async with store.begin() as do:
        await _one(do, org_id)
        await do.write_down(me.id, "ai.let_in", org=org_id, reason=body.reason)
        await do.run(
            "UPDATE ai.stop SET let_in = array_append(array_remove(let_in, :org), :org),"
            " changed_at = now()",
            org=org_id,
        )


@router.post("/organizations/{org_id}/ai/take-out", operation_id="takeOutOfAi", status_code=204)
async def take_out(org_id: UUID, body: Why, me: Me, store: Kept) -> None:
    async with store.begin() as do:
        await _one(do, org_id)
        await do.write_down(me.id, "ai.take_out", org=org_id, reason=body.reason)
        await do.run(
            "UPDATE ai.stop SET let_in = array_remove(let_in, :org), changed_at = now()", org=org_id
        )
