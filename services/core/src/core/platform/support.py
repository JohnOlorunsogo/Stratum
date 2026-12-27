"""Letting support look. Only an owner opens the door, for a day at most, and sees each look."""

from datetime import datetime, timedelta
from uuid import UUID, uuid7

from pydantic import BaseModel

from core.kit import audit
from core.kit.db import Tx
from core.kit.errors import Problem, not_found

LONGEST_HOURS = 24


class SupportAccess(BaseModel):
    id: UUID
    allowed_by: UUID
    allowed_by_name: str | None = None
    allowed_at: datetime
    ends_at: datetime


async def now(tx: Tx) -> SupportAccess | None:
    row = await tx.one(
        "SELECT id, allowed_by, allowed_at, ends_at FROM platform.support_access"
        " WHERE org_id = :org AND ended_at IS NULL AND ends_at > now()",
        org=tx.org_id,
    )
    return SupportAccess.model_validate(row, from_attributes=True) if row else None


async def allow(tx: Tx, hours: int) -> SupportAccess:
    if await now(tx):
        raise Problem(409, "already_allowed", "Support may look already")
    # The last one ran out by itself
    await tx.run(
        "UPDATE platform.support_access SET ended_at = ends_at"
        " WHERE org_id = :org AND ended_at IS NULL",
        org=tx.org_id,
    )
    await tx.run(
        "INSERT INTO platform.support_access (org_id, id, allowed_by, ends_at)"
        " VALUES (:org, :id, :by, now() + :lasts)",
        org=tx.org_id, id=uuid7(), by=tx.user_id, lasts=timedelta(hours=hours),
    )  # fmt: skip
    made = await now(tx)
    assert made is not None and tx.org_id is not None  # noqa: S101, PT018
    await audit.record(
        tx, "support.allowed", target=tx.org_id, kind="organization", hours=str(hours)
    )
    return made


async def end(tx: Tx) -> None:
    if not await tx.run(
        "UPDATE platform.support_access SET ended_at = now(), ended_by = :by"
        " WHERE org_id = :org AND ended_at IS NULL AND ends_at > now()",
        org=tx.org_id, by=tx.user_id,
    ):  # fmt: skip
        raise not_found()
    assert tx.org_id is not None  # noqa: S101
    await audit.record(tx, "support.ended", target=tx.org_id, kind="organization")


async def stop(tx: Tx) -> None:
    """The organization was closed to its owners, who could not end it themselves."""
    if await now(tx):
        await end(tx)


async def looked(tx: Tx, table: str) -> None:
    """Before anything is shown. The lock lets an owner's ending wait, so none slips past it."""
    if not await tx.value(
        "SELECT true FROM platform.support_access"
        " WHERE org_id = :org AND ended_at IS NULL AND ends_at > now() FOR SHARE",
        org=tx.org_id,
    ):
        raise Problem(403, "not_allowed", "No owner lets support look right now")
    assert tx.org_id is not None  # noqa: S101
    await audit.record(tx, "support.looked", target=tx.org_id, kind="organization", table=table)
