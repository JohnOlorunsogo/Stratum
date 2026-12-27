"""What happens when an organization buys, stops paying, or comes to the end of its trial."""

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from core.identity import mails
from core.identity.organizations import ORG_CHANGED, org_of
from core.kit import audit, events
from core.kit.config import settings
from core.kit.db import Database, Module, Tx
from core.kit.errors import not_found
from core.kit.events import EventData
from core.kit.plans import Plan


async def put(
    tx: Tx, plan: Plan, ends_at: datetime | None, *, answer: int | None, failing: bool
) -> None:
    """What it pays for, or paid for once. `failing` while a payment is."""
    before = await tx.one(
        "SELECT name, plan, ends_at, version, paid_answer FROM identity.organization"
        " WHERE id = :org FOR UPDATE",
        org=org_of(tx),
    )
    if before is None:
        raise not_found()
    if answer is not None:
        if answer <= before.paid_answer:
            return
        await tx.run(
            "UPDATE identity.organization SET paid_answer = :n WHERE id = :org",
            n=answer, org=org_of(tx),
        )  # fmt: skip
    # An old subscription that ended does not end a trial given since
    if before.plan == "trial" and ends_at and before.ends_at and (
        ends_at <= datetime.now(UTC) and ends_at < before.ends_at
    ):  # fmt: skip
        return
    # Agreed by hand, and not for a payment to undo
    if before.plan == "enterprise" or (before.plan, before.ends_at) == (plan, ends_at):
        return
    await tx.run(
        "UPDATE identity.organization SET plan = :plan, ends_at = :ends, end_told = NULL,"
        " version = version + 1 WHERE id = :org",
        plan=plan, ends=ends_at, org=org_of(tx),
    )  # fmt: skip
    changed = [n for n, a, b in (("plan", before.plan, plan), ("ends_at", before.ends_at, ends_at))
               if a != b]  # fmt: skip
    await events.emit(
        tx, ORG_CHANGED, subject=org_of(tx), key=org_of(tx),
        data=EventData(version=before.version + 1, changed=changed),
    )  # fmt: skip
    await audit.record(
        tx, "plan.changed", target=org_of(tx), kind="organization", plan_before=before.plan,
        plan=plan, ends=ends_at.isoformat() if ends_at else None,
    )  # fmt: skip
    if failing and ends_at:
        await _tell(tx, "payment_failed", before.name, ends_at)


async def _tell(tx: Tx, kind: mails.Kind, name: str, ends_at: datetime) -> None:
    for r in await tx.all(
        "SELECT u.email FROM identity.membership m JOIN identity.user_account u"
        " ON u.id = m.user_id WHERE m.org_id = :org AND m.ended_at IS NULL"
        " AND (m.role = 'owner' OR 'billing' = ANY(m.extras)) LIMIT 50",
        org=org_of(tx),
    ):  # fmt: skip
        await mails.queue(
            tx, kind, r.email, org=name, org_id=str(org_of(tx)), day=f"{ends_at:%-d %B %Y}"
        )


_WHEN = (7, 1, 0)  # days before the end


async def tell_of_the_end(relay_engine: AsyncEngine, db: Database) -> int:
    """A week before, a day before, and when it has come."""
    if not settings().sells:
        return 0
    async with relay_engine.connect() as conn:
        rows = await conn.execute(
            text(
                "SELECT id FROM identity.organization WHERE status = 'active'"
                " AND ends_at > now() - interval '30 days' AND ends_at < now() + interval '7 days'"
                " AND (end_told IS NULL OR (end_told > 1 AND ends_at < now() + interval '1 day')"
                "   OR (end_told > 0 AND ends_at <= now())) LIMIT 100"
            )
        )
        found: list[UUID] = [r.id for r in rows]
    for org_id in found:
        async with db.transaction(Module.IDENTITY, org_id=org_id) as tx:
            row = await tx.one(
                "SELECT name, plan, ends_at FROM identity.organization WHERE id = :org FOR UPDATE",
                org=org_id,
            )
            if row is None or row.ends_at is None:
                continue
            left = max((row.ends_at - datetime.now(UTC)).total_seconds() / 86400, 0)
            told = next(d for d in reversed(_WHEN) if left <= d) if left <= _WHEN[0] else None
            if told is None:
                continue
            what = "trial" if row.plan == "trial" else "plan"
            kind = f"{what}_{'over' if told == 0 else 'ending'}"
            await _tell(tx, kind, row.name, row.ends_at)  # type: ignore[arg-type]
            await tx.run(
                "UPDATE identity.organization SET end_told = :d WHERE id = :org", d=told, org=org_id
            )
    return len(found)
