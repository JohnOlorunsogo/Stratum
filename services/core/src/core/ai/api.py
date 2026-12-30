"""AI in an organization. Only people come in here, never a program with an API key."""

from contextlib import AbstractAsyncContextManager
from typing import Annotated

from fastapi import APIRouter, Depends, Response

from core.ai import setting
from core.ai.gate import open_here
from core.ai.setting import Setting
from core.identity.public import InOrg, OrgContext, Recently, Session
from core.kit.api import Body, conflict, etag, if_match
from core.kit.db import Module, Tx
from core.kit.errors import Problem, not_found
from core.kit.runtime import Run, Runtime

router = APIRouter(prefix="/v1/orgs/{org_id}/ai", tags=["ai"])
Version = Annotated[int, Depends(if_match)]


class AiSetting(Setting):
    # Operators have not opened AI to this organization, or stopped it. Screens then say nothing
    stopped: bool
    in_plan: bool


class AiSettingChange(Body):
    on: bool


def _ai(run: Runtime, org: OrgContext) -> AbstractAsyncContextManager[Tx]:
    return run.db.transaction(Module.AI, org_id=org.org_id, user_id=org.user_id)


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
    await run.authz.require_read(org.user_id, "can_administer", f"organization:{org.org_id}")
    _administers(org)
    async with _ai(run, org) as tx:
        return await _view(tx, org, await setting.read(tx), response)


@router.patch("/setting", operation_id="changeAiSetting")
async def change_setting(
    body: AiSettingChange, org: InOrg, _: Recently, run: Run, version: Version, response: Response
) -> AiSetting:
    """Switches all of AI on or off, for everyone. Off always works, also after the plan ended."""
    await run.authz.require_change(
        org.user_id, "can_administer", f"organization:{org.org_id}", visible="can_administer"
    )
    _administers(org)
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
