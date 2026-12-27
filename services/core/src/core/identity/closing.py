"""Closing an organization. For 30 days an owner can take it back."""

from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from core.identity import accounts, mails
from core.identity.organizations import ORG_CHANGED, count_other_owners
from core.kit import audit, events
from core.kit.db import Database, Module, Tx
from core.kit.errors import Problem, not_found
from core.kit.events import EventData

CAN_BE_TAKEN_BACK = timedelta(days=30)
_REMIND = timedelta(days=7)


async def _changed(tx: Tx, org_id: UUID, version: int) -> None:
    """Open screens find out at once whether they may stay."""
    await events.emit(
        tx, ORG_CHANGED, subject=org_id, key=org_id,
        data=EventData(version=version, changed=["status"]),
    )  # fmt: skip


def _day(at: datetime) -> str:
    return f"{at:%-d %B %Y}"


async def check(tx: Tx, org_id: UUID, name: str) -> None:
    """`name` is typed by hand, so that nobody closes the wrong one."""
    org = await tx.one(
        "SELECT name, status FROM identity.organization WHERE id = :org FOR UPDATE", org=org_id
    )
    if org is None:
        raise not_found()
    if " ".join(name.split()).casefold() != " ".join(org.name.split()).casefold():
        raise Problem(422, "wrong_name", "That is not the name of this organization", field="name")
    if org.status != "active":
        raise Problem(409, "not_open", "This organization is not open")


async def begin(tx: Tx, org_id: UUID, name: str) -> datetime:
    await check(tx, org_id, name)
    row = await tx.one(
        "UPDATE identity.organization SET status = 'closing', closes_at = now() + :kept,"
        " closing_by = :by, closing_told = false, version = version + 1"
        " WHERE id = :org RETURNING closes_at, version",
        org=org_id, by=tx.user_id, kept=CAN_BE_TAKEN_BACK,
    )  # fmt: skip
    assert row is not None and tx.user_id is not None  # noqa: S101, PT018
    await _changed(tx, org_id, row.version)
    await audit.record(tx, "organization.closing", target=org_id, kind="organization")
    who = await accounts.name_of(tx, tx.user_id)
    await mails.to_owners(tx, "organization_closing", by=who, day=_day(row.closes_at))
    closes_at: datetime = row.closes_at
    return closes_at


async def take_back(tx: Tx, org_id: UUID) -> None:
    version = await tx.value(
        "UPDATE identity.organization SET status = 'active', closes_at = NULL, closing_by = NULL,"
        " version = version + 1 WHERE id = :org AND status = 'closing' AND closes_at > now()"
        " RETURNING version",
        org=org_id,
    )
    if version is None:
        raise Problem(409, "not_closing", "It is not being closed, or it is too late to keep it")
    await _changed(tx, org_id, version)
    await audit.record(tx, "organization.kept", target=org_id, kind="organization")
    await mails.to_owners(tx, "organization_kept")


async def give_up(tx: Tx, org_id: UUID, owner: UUID) -> None:
    """Its only owner deletes their account before we ever let it open."""
    if await count_other_owners(tx, owner):
        return
    await tx.run(
        "UPDATE identity.organization SET status = 'closed', closes_at = now() + :wait,"
        " version = version + 1 WHERE id = :org AND status = 'held' AND EXISTS ("
        "  SELECT 1 FROM identity.membership WHERE org_id = :org AND user_id = :owner"
        "  AND role = 'owner' AND ended_at IS NULL)",
        org=org_id, owner=owner, wait=CAN_BE_TAKEN_BACK,
    )  # fmt: skip


async def remind(engine: AsyncEngine, db: Database) -> int:
    """A job. Once, a week before the end."""
    async with engine.connect() as conn:
        rows = await conn.execute(
            text(
                "SELECT id FROM identity.organization WHERE status = 'closing' AND NOT closing_told"
                " AND closes_at < now() + :soon LIMIT 100"
            ),
            {"soon": _REMIND},
        )
        found: list[UUID] = [r.id for r in rows]
    for org_id in found:
        async with db.transaction(Module.IDENTITY, org_id=org_id) as tx:
            closes_at = await tx.value(
                "UPDATE identity.organization SET closing_told = true"
                " WHERE id = :org AND status = 'closing' AND NOT closing_told RETURNING closes_at",
                org=org_id,
            )
            if closes_at:
                await mails.to_owners(tx, "organization_closing_soon", day=_day(closes_at))
    return len(found)


async def due(engine: AsyncEngine) -> list[UUID]:
    async with engine.connect() as conn:
        rows = await conn.execute(
            text(
                "SELECT id FROM identity.organization WHERE status IN ('closing', 'closed')"
                " AND closes_at <= now() ORDER BY closes_at LIMIT 100"
            )
        )
        return [r.id for r in rows]


async def shut(tx: Tx, org_id: UUID) -> str | None:
    """From here there is no way back. Returns its plan, or None if an owner was faster."""
    plan: str | None = await tx.value(
        "UPDATE identity.organization SET status = 'closed'"
        " WHERE id = :org AND status IN ('closing', 'closed') AND closes_at <= now()"
        " RETURNING plan",
        org=org_id,
    )
    return plan


async def say_goodbye(tx: Tx, org_id: UUID) -> None:
    """Written while we still know who its owners are, and once, however often the rest is tried.
    Those we refused were never told of it."""
    if await tx.value(
        "UPDATE identity.organization SET closing_by = NULL"
        " WHERE id = :org AND closing_by IS NOT NULL RETURNING true",
        org=org_id,
    ):
        await mails.to_owners(tx, "organization_deleted", outlives=True)
