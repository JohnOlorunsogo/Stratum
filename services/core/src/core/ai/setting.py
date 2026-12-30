"""The one switch that an organization has for all of AI."""

from datetime import datetime

from pydantic import BaseModel

from core.kit import audit
from core.kit.db import Tx


class Setting(BaseModel):
    on: bool = False
    changed_at: datetime | None = None
    version: int = 0


async def read(tx: Tx) -> Setting:
    row = await tx.one(
        'SELECT is_on AS "on", changed_at, version FROM ai.setting WHERE org_id = :org',
        org=tx.org_id,
    )
    return Setting.model_validate(row, from_attributes=True) if row else Setting()


async def switch(tx: Tx, version: int, *, on: bool) -> Setting | None:
    """None when someone else changed it first."""
    assert tx.org_id is not None  # noqa: S101
    now = await read(tx)
    if now.version != version:
        return None
    if now.on == on:
        return now
    # Two at once: the second one finds a version it does not expect
    row = await tx.one(
        "INSERT INTO ai.setting AS s (org_id, version, is_on) VALUES (:org, :version, :on)"
        " ON CONFLICT (org_id) DO UPDATE SET version = excluded.version, is_on = excluded.is_on,"
        "  changed_at = now() WHERE s.version = excluded.version - 1"
        ' RETURNING is_on AS "on", changed_at, version',
        org=tx.org_id, version=version + 1, on=on,
    )  # fmt: skip
    if row is None:
        return None
    await audit.record(
        tx, "ai.switched_on" if on else "ai.switched_off", target=tx.org_id, kind="organization"
    )
    return Setting.model_validate(row, from_attributes=True)
