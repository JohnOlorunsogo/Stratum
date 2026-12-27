"""An owner lets support look, and ends it."""

from contextlib import AbstractAsyncContextManager

from fastapi import APIRouter
from pydantic import Field

from core.identity.public import InOrg, OrgContext, Recently, names, support_allowed
from core.kit.api import Body
from core.kit.db import Module, Tx
from core.kit.errors import Problem, not_found
from core.kit.runtime import Run, Runtime
from core.platform import support
from core.platform.support import LONGEST_HOURS, SupportAccess

router = APIRouter(prefix="/v1/orgs/{org_id}/support-access", tags=["organization"])


class AllowSupport(Body):
    hours: int = Field(ge=1, le=LONGEST_HOURS)


def _platform(run: Runtime, org: OrgContext) -> AbstractAsyncContextManager[Tx]:
    return run.db.transaction(Module.PLATFORM, org_id=org.org_id, user_id=org.user_id)


async def _administers(org: OrgContext, run: Runtime) -> None:
    await run.authz.require_change(
        org.user_id, "can_administer", f"organization:{org.org_id}", visible="can_list_people"
    )
    if org.role not in ("owner", "administrator"):
        raise not_found()


@router.get("", operation_id="getSupportAccess")
async def read(org: InOrg, run: Run) -> SupportAccess | None:
    await _administers(org, run)
    async with _platform(run, org) as tx:
        found = await support.now(tx)
    if found is None:
        return None
    known = await names(run, org.org_id, {found.allowed_by})
    return found.model_copy(update={"allowed_by_name": known.get(found.allowed_by)})


@router.post("", operation_id="allowSupport", status_code=201)
async def allow(body: AllowSupport, org: InOrg, _: Recently, run: Run) -> SupportAccess:
    """For owners. Support can then read what is here, and change nothing. All owners are told."""
    await _administers(org, run)
    if org.role != "owner":
        raise Problem(403, "owners_only", "Only an owner can do that")
    async with _platform(run, org) as tx:
        made = await support.allow(tx, body.hours)
    await support_allowed(run, org.org_id, org.user_id, body.hours)
    return made


@router.delete("", operation_id="endSupport", status_code=204)
async def end(org: InOrg, run: Run) -> None:
    await _administers(org, run)
    async with _platform(run, org) as tx:
        await support.end(tx)
