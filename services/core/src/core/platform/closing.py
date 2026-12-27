"""Closing an organization, and deleting everything of it 30 days later."""

import json
from datetime import timedelta
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from core.identity import public as identity
from core.kit.db import Module
from core.kit.erasing import erase_audit, erase_rows
from core.kit.logs import log
from core.kit.runtime import Runtime
from core.platform import subscriptions
from core.work.public import project_ids

# The audit log outlives the rest, because the blueprint promises it for that long
_AUDIT_STAYS = {"enterprise": timedelta(days=7 * 365)}
_AUDIT_STAYS_ELSE = timedelta(days=365)


async def _erase(engine: AsyncEngine, run: Runtime, org_id: UUID) -> None:
    """Each step can be done again, so a failure in the middle only means a second try."""
    plan = await identity.shut_for_good(run, org_id)
    if plan is None:
        return
    await subscriptions.stop(run, org_id)
    for kind, ids in (
        ("project", await project_ids(run, org_id)),
        ("team", await identity.team_ids(run, org_id)),
        ("organization", [org_id]),
    ):
        for i in ids:
            await run.authz.replace_grants(f"{kind}:{i}", ())
    await identity.forget_sso(run, org_id)
    files = await run.storage.erase_below(f"{org_id}/")

    async def last(so_far: dict[str, int]) -> None:
        # Once the organization itself is gone, nothing leads here again. So this comes before,
        # or its audit log would stay for ever
        async with run.db.transaction(Module.PLATFORM, org_id=org_id) as tx:
            await tx.run(
                "INSERT INTO platform.closure (organization, rows, files, audit_until)"
                " VALUES (:org, CAST(:rows AS jsonb), :files, now() + :stays)"
                " ON CONFLICT (organization) DO NOTHING",
                org=org_id, rows=json.dumps(so_far), files=files,
                stays=_AUDIT_STAYS.get(plan, _AUDIT_STAYS_ELSE),
            )  # fmt: skip
        await identity.say_goodbye(run, org_id)

    rows = await erase_rows(engine, org_id, last)
    log.info(
        "an organization was deleted",
        extra={"organization": str(org_id), "rows": sum(rows.values()), "files": files},
    )


async def erase_closed(engine: AsyncEngine, run: Runtime) -> int:
    """A job."""
    failed: Exception | None = None
    for org_id in await identity.closed_organizations(engine):
        try:
            await _erase(engine, run, org_id)
        except Exception as e:
            log.exception("an organization is not deleted yet", extra={"organization": str(org_id)})
            failed = e
    async with engine.connect() as conn:
        old = await conn.execute(
            text(
                "SELECT organization FROM platform.closure"
                " WHERE audit_gone IS NULL AND audit_until <= now()"
            )
        )
        gone: list[UUID] = [r.organization for r in old]
    for org_id in gone:
        await erase_audit(engine, org_id)
        async with run.db.transaction(Module.PLATFORM, org_id=org_id) as tx:
            await tx.run(
                "UPDATE platform.closure SET audit_gone = now() WHERE organization = :org",
                org=org_id,
            )
    if failed:
        raise failed  # Seen in the console
    return 0
