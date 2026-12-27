"""What crosses organizations: work for operators and for scheduled jobs. No request gets here."""

import json
from datetime import datetime
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from core.identity import accounts, mails, organizations
from core.identity.organizations import ORG_CHANGED
from core.kit import audit, events
from core.kit.db import Database, Module, Tx
from core.kit.errors import Problem, not_found
from core.kit.events import EventData
from core.kit.plans import Plan, What


class Held(BaseModel):
    id: UUID
    name: str
    held_reason: str
    created_at: datetime
    created_by: UUID


async def held(engine: AsyncEngine) -> list[Held]:
    async with engine.connect() as conn:
        rows = await conn.execute(
            text(
                "SELECT id, name, held_reason, created_at, created_by FROM identity.organization"
                " WHERE status = 'held' ORDER BY created_at"
            )
        )
        return [Held.model_validate(r, from_attributes=True) for r in rows]


async def decide(db: Database, org_id: UUID, *, approve: bool) -> str:
    async with db.transaction(Module.IDENTITY, org_id=org_id) as tx:
        row = await tx.one(
            "UPDATE identity.organization SET status = :status, version = version + 1,"
            " closes_at = CASE WHEN :status = 'closed' THEN now() + interval '30 days' END"
            " WHERE id = :id AND status = 'held' RETURNING name, created_by",
            status="active" if approve else "closed", id=org_id,
        )  # fmt: skip
        if row is None:
            raise not_found()
        if not approve:
            await audit.record(tx, "organization.refused", target=org_id, kind="organization")
        else:
            await audit.record(tx, "organization.approved", target=org_id, kind="organization")
            email = await accounts.email_of(tx, row.created_by)
            await mails.queue(tx, "organization_approved", email, org=row.name)
        return str(row.name)


async def reset(db: Database, org_id: UUID, user_id: UUID) -> None:
    """For a sole owner who lost every way to sign in, once they have shown who they are."""
    async with db.transaction(Module.IDENTITY, org_id=org_id) as tx:
        await organizations.start_reset(tx, user_id, operator=True)


async def unlock(db: Database, org_id: UUID, user_id: UUID) -> None:
    """For a sole owner closed out by a reset that another organization approved. Nobody inside
    can let them back in."""
    async with db.transaction(Module.IDENTITY, org_id=org_id) as tx:
        await organizations.unlock(tx, user_id, operator=True)


async def domains_due(engine: AsyncEngine) -> list[tuple[UUID, UUID, str]]:
    """Weekly, or daily once the record has gone missing."""
    async with engine.connect() as conn:
        rows = await conn.execute(
            text(
                "SELECT org_id, id, name FROM identity.domain WHERE verified_at IS NOT NULL"
                " AND checked_at < now() - CASE WHEN failing_since IS NULL"
                "   THEN interval '7 days' ELSE interval '1 day' END LIMIT 1000"
            )
        )
        return [(r.org_id, r.id, r.name) for r in rows]


async def forget_old(db: Database) -> None:
    """Sent mail, finished steps and dead sessions hold personal data and have no more use."""
    async with db.transaction(Module.IDENTITY, org_id=None) as tx:
        for statement in (
            "DELETE FROM identity.mail WHERE created_at < now() - interval '14 days'",
            "DELETE FROM identity.flow WHERE expires_at < now() - interval '1 day'",
            "DELETE FROM identity.session WHERE started_at < now() - interval '90 days'",
            "DELETE FROM identity.device WHERE seen_at < now() - interval '400 days'",
        ):
            await tx.run(statement)


# --- what an operator does from the console -----------------------------------


async def _change(tx: Tx, org_id: UUID, version: int, changed: list[str]) -> None:
    """Open screens find out at once whether they may stay."""
    await events.emit(
        tx, ORG_CHANGED, subject=org_id, key=org_id,
        data=EventData(version=version, changed=changed),
    )  # fmt: skip


async def suspend(db: Database, org_id: UUID, why: str) -> None:
    """Closes it to everyone, and deletes nothing. `why` goes to its owners."""
    async with db.transaction(Module.IDENTITY, org_id=org_id) as tx:
        version = await tx.value(
            "UPDATE identity.organization SET status = 'suspended', version = version + 1"
            " WHERE id = :id AND status = 'active' RETURNING version",
            id=org_id,
        )
        if version is None:
            raise Problem(409, "not_open", "This organization is not open")
        await _change(tx, org_id, version, ["status"])
        await audit.record(
            tx, "organization.suspended", target=org_id, kind="organization", by="support"
        )
        await mails.to_owners(tx, "organization_suspended", why=why)


async def reopen(db: Database, org_id: UUID) -> None:
    async with db.transaction(Module.IDENTITY, org_id=org_id) as tx:
        version = await tx.value(
            "UPDATE identity.organization SET status = 'active', version = version + 1"
            " WHERE id = :id AND status = 'suspended' RETURNING version",
            id=org_id,
        )
        if version is None:
            raise Problem(409, "not_suspended", "This organization is not suspended")
        await _change(tx, org_id, version, ["status"])
        await audit.record(
            tx, "organization.reopened", target=org_id, kind="organization", by="support"
        )
        await mails.to_owners(tx, "organization_reopened")


async def agree(
    db: Database, org_id: UUID, version: int, *, plan: Plan, ends_at: datetime | None,
    limits: dict[What, int],
) -> None:  # fmt: skip
    """What was agreed with one customer, apart from what Stripe sells."""
    async with db.transaction(Module.IDENTITY, org_id=org_id) as tx:
        now = await tx.one(
            "SELECT plan, ends_at, agreed, version FROM identity.organization"
            " WHERE id = :id FOR UPDATE",
            id=org_id,
        )
        if now is None:
            raise not_found()
        if now.version != version:
            raise Problem(412, "version_conflict", "This organization changed. Look again")
        if (now.plan, now.ends_at) != (plan, ends_at) and plan in ("team", "business"):
            raise Problem(422, "paid_plan", "What is paid for follows the subscription")
        if plan == "trial" and ends_at is None:
            raise Problem(422, "trial_ends", "A trial has to end on some day")
        await tx.run(
            "UPDATE identity.organization SET plan = :plan, ends_at = :ends, end_told = NULL,"
            " agreed = CAST(:agreed AS jsonb), version = version + 1 WHERE id = :id",
            plan=plan, ends=ends_at, agreed=json.dumps(limits), id=org_id,
        )  # fmt: skip
        changed = [
            n for n, a, b in (
                ("plan", now.plan, plan), ("ends_at", now.ends_at, ends_at),
                ("agreed", now.agreed, limits),
            ) if a != b
        ]  # fmt: skip
        if not changed:
            return
        await _change(tx, org_id, now.version + 1, changed)
        await audit.record(
            tx, "plan.changed", target=org_id, kind="organization", by="support",
            plan_before=now.plan, plan=plan, ends=ends_at.isoformat() if ends_at else None,
            **{f"room_for_{k}": str(v) for k, v in limits.items()},
        )  # fmt: skip


async def ask_to_look(db: Database, org_id: UUID, why: str) -> None:
    async with db.transaction(Module.IDENTITY, org_id=org_id) as tx:
        await mails.to_owners(tx, "support_asked", why=why)
