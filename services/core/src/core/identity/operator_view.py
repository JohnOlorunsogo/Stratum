"""What crosses organizations: work for operators and for scheduled jobs. No request gets here."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from core.identity import accounts, mails, organizations
from core.kit import audit
from core.kit.db import Database, Module
from core.kit.errors import not_found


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
            "UPDATE identity.organization SET status = :status, version = version + 1"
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


async def reset(db: Database, org_id: UUID, email: str) -> None:
    """For a sole owner who lost every way to sign in, once they have shown who they are."""
    async with db.transaction(Module.IDENTITY, org_id=org_id) as tx:
        user_id = await accounts.id_for_email(tx, email)
        if user_id is None:
            raise not_found()
        await organizations.start_reset(tx, user_id, operator=True)


async def unlock(db: Database, org_id: UUID, email: str) -> None:
    """For a sole owner closed out by a reset that another organization approved. Nobody inside
    can let them back in."""
    async with db.transaction(Module.IDENTITY, org_id=org_id) as tx:
        user_id = await accounts.id_for_email(tx, email)
        if user_id is None:
            raise not_found()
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
