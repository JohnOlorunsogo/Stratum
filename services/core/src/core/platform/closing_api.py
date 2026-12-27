"""An owner closes the organization, or takes that back."""

from datetime import datetime

from fastapi import APIRouter
from pydantic import BaseModel, Field

from core.identity.public import (
    InOrg,
    OrgContext,
    Recently,
    begin_closing,
    may_close,
    take_back_closing,
)
from core.kit.api import Body
from core.kit.errors import Problem
from core.kit.runtime import Run, Runtime
from core.platform import subscriptions

router = APIRouter(prefix="/v1/orgs/{org_id}/closing", tags=["organization"])


class Close(Body):
    # Typed by hand
    name: str = Field(max_length=200)


class Closing(BaseModel):
    # Until then an owner can take it back
    closes_at: datetime


async def _owns(org: OrgContext, run: Runtime) -> None:
    await run.authz.require_change(
        org.user_id, "can_own", f"organization:{org.org_id}", visible="can_list_people"
    )
    # The permission engine may lag a moment behind. The database does not
    if org.role != "owner":
        raise Problem(403, "owners_only", "Only an owner can do that")


@router.post("", operation_id="closeOrganization")
async def close(body: Close, org: InOrg, _: Recently, run: Run) -> Closing:
    """Nobody can open it any more. After 30 days everything in it is deleted."""
    await _owns(org, run)
    await may_close(run, org.org_id, body.name)
    # First, so that nothing more is charged for something that is closed
    await subscriptions.cancel_if_bought(run, org.org_id)
    return Closing(closes_at=await begin_closing(run, org.org_id, org.user_id, body.name))


@router.delete("", operation_id="keepOrganization", status_code=204)
async def keep(org: InOrg, _: Recently, run: Run) -> None:
    """Everything is as it was. A subscription stays cancelled until someone keeps it."""
    await _owns(org, run)
    await take_back_closing(run, org.org_id, org.user_id)
