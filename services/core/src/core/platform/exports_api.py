"""Asking for all that the organization has, and fetching it."""

from contextlib import AbstractAsyncContextManager
from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel

from core.identity.public import InOrg, OrgContext, Recently, export_asked, names
from core.kit import audit
from core.kit.db import Module, Tx
from core.kit.errors import Problem, not_found
from core.kit.runtime import Run, Runtime
from core.platform import exports
from core.platform.exports import OPEN_SECONDS, WholeExport, key_of

router = APIRouter(prefix="/v1/orgs/{org_id}/exports", tags=["organization"])


class ExportLink(BaseModel):
    # Works for two minutes. A download that began goes on
    url: str


def _platform(run: Runtime, org: OrgContext) -> AbstractAsyncContextManager[Tx]:
    return run.db.transaction(Module.PLATFORM, org_id=org.org_id, user_id=org.user_id)


async def _administers(org: OrgContext, run: Runtime) -> None:
    await run.authz.require_change(
        org.user_id, "can_administer", f"organization:{org.org_id}", visible="can_list_people"
    )
    # The permission engine may lag a moment behind a lost permission. The database does not
    if org.role not in ("owner", "administrator"):
        raise not_found()


@router.get("", operation_id="listWholeExports")
async def list_exports(org: InOrg, run: Run) -> list[WholeExport]:
    await _administers(org, run)
    async with _platform(run, org) as tx:
        found = await exports.listed(tx)
    known = await names(run, org.org_id, {e.asked_by for e in found})
    return [e.model_copy(update={"asked_by_name": known.get(e.asked_by)}) for e in found]


@router.post("", operation_id="askForWholeExport", status_code=201)
async def ask_for_export(org: InOrg, _: Recently, run: Run) -> WholeExport:
    """All tables as JSON and CSV, and all files, also of private projects. The owners are told."""
    await _administers(org, run)
    async with _platform(run, org) as tx:
        await exports.check_free(tx)
    # First, so that no export is made that the owners were not told about
    await export_asked(run, org.org_id, org.user_id)
    async with _platform(run, org) as tx:
        made = await exports.ask(tx)
        await audit.record(tx, "export.asked", target=org.org_id, kind="organization")
    return made


@router.post("/{export_id}/link", operation_id="openWholeExport")
async def open_export(export_id: UUID, org: InOrg, _: Recently, run: Run) -> ExportLink:
    await _administers(org, run)
    async with _platform(run, org) as tx:
        found = await exports.get(tx, export_id)
        if found.state != "ready" or not found.expires_at or found.expires_at < datetime.now(UTC):
            raise Problem(409, "export_not_there", "This export is not there, or not any more")
        await audit.record(tx, "export.opened", target=org.org_id, kind="organization")
    name = f"stratum-{found.asked_at:%Y-%m-%d}.zip"
    return ExportLink(
        url=run.storage.download_link(key_of(org.org_id, export_id), name, OPEN_SECONDS)
    )


@router.delete("/{export_id}", operation_id="removeWholeExport", status_code=204)
async def remove_export(export_id: UUID, org: InOrg, run: Run) -> None:
    await _administers(org, run)
    async with _platform(run, org) as tx:
        await exports.forget(run, tx, export_id)
        await audit.record(tx, "export.removed", target=org.org_id, kind="organization")
