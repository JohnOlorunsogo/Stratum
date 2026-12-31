"""AI in an organization. Only people come in here, never a program with an API key."""

from contextlib import AbstractAsyncContextManager
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel

from core.ai import connections, setting
from core.ai.connections import Connection, NewConnection
from core.ai.gate import WithAi, open_here
from core.ai.setting import Setting
from core.identity.public import InOrg, OrgContext, Recently, Session
from core.kit.api import Body, Idempotency, conflict, etag, if_match
from core.kit.db import Module, Tx
from core.kit.errors import Problem, not_found
from core.kit.runtime import Run, Runtime

router = APIRouter(prefix="/v1/orgs/{org_id}/ai", tags=["ai"])
Version = Annotated[int, Depends(if_match)]
Repeatable = Annotated[Idempotency, Depends()]


class AiSetting(Setting):
    # Operators have not opened AI to this organization, or stopped it. Screens then say nothing
    stopped: bool
    in_plan: bool


class AiSettingChange(Body):
    on: bool


def _ai(run: Runtime, org: OrgContext) -> AbstractAsyncContextManager[Tx]:
    return run.db.transaction(Module.AI, org_id=org.org_id, user_id=org.user_id)


async def _may_change(run: Runtime, org: OrgContext) -> None:
    await run.authz.require_change(
        org.user_id, "can_administer", f"organization:{org.org_id}", visible="can_administer"
    )
    _administers(org)


async def _may_look(run: Runtime, org: OrgContext) -> None:
    await run.authz.require_read(org.user_id, "can_administer", f"organization:{org.org_id}")
    _administers(org)


def _administers(org: OrgContext) -> None:
    # The permission engine may lag a moment behind a lost role. The database does not
    if org.role not in ("owner", "administrator"):
        raise not_found()


async def _view(tx: Tx, org: OrgContext, now: Setting, response: Response) -> AiSetting:
    response.headers["ETag"] = etag(now.version)
    s = org.standing
    return AiSetting(
        **now.model_dump(), stopped=not await open_here(tx), in_plan=s.has("ai") and not s.over
    )


@router.get("/setting", operation_id="getAiSetting")
async def get_setting(org: InOrg, _: Session, run: Run, response: Response) -> AiSetting:
    await _may_look(run, org)
    async with _ai(run, org) as tx:
        return await _view(tx, org, await setting.read(tx), response)


@router.patch("/setting", operation_id="changeAiSetting")
async def change_setting(
    body: AiSettingChange, org: InOrg, _: Recently, run: Run, version: Version, response: Response
) -> AiSetting:
    """Switches all of AI on or off, for everyone. Off always works, also after the plan ended."""
    await _may_change(run, org)
    async with _ai(run, org) as tx:
        if body.on:
            if not await open_here(tx):
                raise Problem(409, "ai_stopped", "AI is not open to this organization")
            org.standing.still_runs()
            org.standing.need("ai")
        after = await setting.switch(tx, version, on=body.on)
        if after is None:
            now = await setting.read(tx)
            raise conflict(now, now.version)
        return await _view(tx, org, after, response)


# --- the models it connected ----------------------------------------------------


class Connections(BaseModel):
    items: list[Connection]
    # The names of the boxes on the server's own network that this organization may connect
    boxes: list[str]


@router.get("/connections", operation_id="listAiConnections")
async def list_connections(org: InOrg, _: Session, run: Run) -> Connections:
    """Also while AI is off: it says who still has a key here."""
    await _may_look(run, org)
    async with _ai(run, org) as tx:
        return Connections(
            items=await connections.listed(tx),
            boxes=[b.name for b in connections.boxes(org.org_id)],
        )


@router.post("/connections", status_code=201, operation_id="addAiConnection")
async def add_connection(
    body: NewConnection, org: WithAi, _: Recently, run: Run, once: Repeatable
) -> Connection:
    """The key is never shown again. To change anything, add another and remove this one."""
    await _may_change(run, org)
    address = None if body.box else await connections.address_of(body)
    async with _ai(run, org) as tx:
        return await once.run(tx, body, Connection, lambda: connections.add(tx, body, address))


@router.delete("/connections/{connection_id}", status_code=204, operation_id="removeAiConnection")
async def remove_connection(connection_id: UUID, org: InOrg, _: Recently, run: Run) -> None:
    """The key is gone at once. Works also while AI is off, stopped, or the plan has ended."""
    await _may_change(run, org)
    async with _ai(run, org) as tx:
        await connections.remove(tx, connection_id)


@router.post("/connections/{connection_id}/test", status_code=202, operation_id="testAiConnection")
async def try_connection(connection_id: UUID, org: WithAi, _: Session, run: Run) -> Connection:
    """Tries out what the model can do, which takes some minutes and costs tokens. It is done by
    itself when a model is added, and each night. Asking again while one waits changes nothing."""
    await _may_change(run, org)
    async with _ai(run, org) as tx:
        return await connections.try_again(tx, connection_id)
