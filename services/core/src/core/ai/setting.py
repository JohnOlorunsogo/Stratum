"""The one switch that an organization has for all of AI, and its monthly limit."""

from datetime import datetime

from pydantic import BaseModel

from core.ai import proposals
from core.kit import audit
from core.kit.db import Tx


class Setting(BaseModel):
    on: bool = False
    # In tokens, for everything that AI does here
    monthly_limit: int = 5_000_000
    changed_at: datetime | None = None
    version: int = 0


_ROW = 'is_on AS "on", monthly_limit, changed_at, version'


async def read(tx: Tx) -> Setting:
    row = await tx.one(
        f"SELECT {_ROW} FROM ai.setting WHERE org_id = :org",  # noqa: S608
        org=tx.org_id,
    )
    return Setting.model_validate(row, from_attributes=True) if row else Setting()


async def is_on_for_sure(tx: Tx) -> bool:
    """And stays so until this transaction ends."""
    return bool(
        await tx.value("SELECT is_on FROM ai.setting WHERE org_id = :org FOR SHARE", org=tx.org_id)
    )


async def change(
    tx: Tx, version: int, *, on: bool | None = None, monthly_limit: int | None = None
) -> Setting | None:
    """None when someone else changed it first."""
    assert tx.org_id is not None  # noqa: S101
    now = await read(tx)
    if now.version != version:
        return None
    on = now.on if on is None else on
    monthly_limit = now.monthly_limit if monthly_limit is None else monthly_limit
    if (now.on, now.monthly_limit) == (on, monthly_limit):
        return now
    # Two at once: the second one finds a version it does not expect
    row = await tx.one(
        "INSERT INTO ai.setting AS s (org_id, version, is_on, monthly_limit)"  # noqa: S608
        " VALUES (:org, :version, :on, :most)"
        " ON CONFLICT (org_id) DO UPDATE SET version = excluded.version, is_on = excluded.is_on,"
        "  monthly_limit = excluded.monthly_limit, changed_at = now()"
        f" WHERE s.version = excluded.version - 1 RETURNING {_ROW}",
        org=tx.org_id, version=version + 1, on=on, most=monthly_limit,
    )  # fmt: skip
    if row is None:
        return None
    if now.on and not on:
        # Switched on again, nobody finds drafts from before
        await proposals.end_open(tx)
    if now.on != on:
        await audit.record(
            tx, "ai.switched_on" if on else "ai.switched_off", target=tx.org_id, kind="organization"
        )
    if now.monthly_limit != monthly_limit:
        await audit.record(
            tx, "ai.limit_changed", target=tx.org_id, kind="organization",
            old=str(now.monthly_limit), new=str(monthly_limit),
        )  # fmt: skip
    return Setting.model_validate(row, from_attributes=True)
