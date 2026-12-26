from contextlib import AbstractAsyncContextManager
from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Response

from core.identity.public import InOrg, OrgContext, names
from core.kit import audit, sheets
from core.kit.api import Body, Limit, Page, decode_cursor, encode_cursor
from core.kit.db import Module, Tx
from core.kit.errors import not_found
from core.kit.runtime import Run, Runtime
from core.platform import audit_log
from core.platform.audit_log import AuditRecord

router = APIRouter(prefix="/v1/orgs/{org_id}", tags=["audit"])
MOST_EXPORTED = 50_000


def _platform(run: Runtime, org: OrgContext) -> AbstractAsyncContextManager[Tx]:
    return run.db.transaction(Module.PLATFORM, org_id=org.org_id, user_id=org.user_id)


async def _auditor(org: OrgContext, run: Runtime) -> None:
    await run.authz.require_read(org.user_id, "can_read_audit", f"organization:{org.org_id}")
    # The permission engine may lag a moment behind a lost permission. The database does not.
    if "auditor" not in org.extras:
        raise not_found()


class AuditFilter(Body):
    actor: UUID | None = None
    action: str | None = None
    since: datetime | None = None
    until: datetime | None = None


async def _named(run: Runtime, org: OrgContext, records: list[AuditRecord]) -> list[AuditRecord]:
    ids = {r.actor_id for r in records if r.actor_id}
    ids |= {r.target_id for r in records if r.target_kind == "user"}
    known = await names(run, org.org_id, ids)
    for r in records:
        r.actor_name = known.get(r.actor_id) if r.actor_id else None
        r.target_name = known.get(r.target_id) if r.target_kind == "user" else None
    return records


@router.get("/audit-events", operation_id="listAuditEvents")
async def list_audit_events(
    org: InOrg, run: Run, limit: Limit = 50, cursor: str | None = None,
    actor: UUID | None = None, action: Annotated[str | None, Query(max_length=60)] = None,
    since: datetime | None = None, until: datetime | None = None,
) -> Page[AuditRecord]:  # fmt: skip
    await _auditor(org, run)
    before = decode_cursor(cursor, (int,))[0] if cursor else None
    async with _platform(run, org) as tx:
        found = await audit_log.search(
            tx, before=before, limit=limit + 1, actor=actor, action=action, since=since,
            until=until,
        )  # fmt: skip
    items = await _named(run, org, found[:limit])
    more = len(found) > limit
    return Page(items=items, next_cursor=encode_cursor(items[-1].seq) if more else None)


_HEAD = ("number", "time_utc", "person_id", "person", "action", "target_kind", "target_id",
         "target", "address", "device", "detail")  # fmt: skip


def _cells(r: AuditRecord) -> tuple[object, ...]:
    detail = "; ".join(f"{k}={v}" for k, v in sorted(r.detail.items()))
    return (r.seq, r.at.isoformat(), r.actor_id, r.actor_name, r.action, r.target_kind,
            r.target_id, r.target_name, r.ip, r.device, detail)  # fmt: skip


@router.post("/audit-events/export", operation_id="exportAuditEvents")
async def export_audit_events(body: AuditFilter, org: InOrg, run: Run) -> Response:
    """The newest 50,000 matching records as CSV. The export itself goes on the log."""
    await _auditor(org, run)
    async with _platform(run, org) as tx:
        found = await audit_log.search(tx, before=None, limit=MOST_EXPORTED, **body.model_dump())
        await audit.record(
            tx, "audit.exported", target=org.org_id, kind="organization", records=str(len(found))
        )
    rows = map(_cells, await _named(run, org, found))
    return Response(
        sheets.write(_HEAD, rows), media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="audit-log.csv"'},
    )  # fmt: skip
