"""How a project is doing, in its lead's words. Updates follow each other and are never edited."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel

from core.kit import events
from core.kit.db import Tx
from core.kit.events import EventData
from core.work.base import columns, org_of, read
from core.work.happenings import PROJECT_CHANGED
from core.work.projects import Health


class Update(BaseModel):
    id: UUID
    health: Health
    reason: str
    author_id: UUID
    at: datetime
    # Its lead began with a draft of AI, and may have changed every word of it
    drafted_with_ai: bool


_ROW = f"{columns(Update, 'drafted_with_ai')}, ai_run_id IS NOT NULL AS drafted_with_ai"


async def post(
    tx: Tx, project_id: UUID, health: Health, reason: str, *, ai_run_id: UUID | None = None
) -> Update:
    """Call `members.lead` first. `ai_run_id` is what the lead says: AI is another module, and to
    call one's own words drafted harms nobody."""
    row = await tx.one(
        "INSERT INTO work.project_update (org_id, project_id, health, reason, author_id, ai_run_id)"  # noqa: S608
        f" VALUES (:org, :p, :health, :reason, :by, :ai) RETURNING {_ROW}",
        org=org_of(tx), p=project_id, health=health, reason=reason, by=tx.user_id, ai=ai_run_id,
    )  # fmt: skip
    version = await tx.value(
        "UPDATE work.project SET health = :health, version = version + 1"
        " WHERE org_id = :org AND id = :p RETURNING version",
        org=org_of(tx), p=project_id, health=health,
    )  # fmt: skip
    await events.emit(
        tx, PROJECT_CHANGED, subject=project_id, key=project_id,
        data=EventData(version=version, changed=["health"]),
    )  # fmt: skip
    return read(Update, row)


async def of_project(
    tx: Tx, project_id: UUID, *, before: tuple[datetime, UUID] | None, limit: int
) -> list[Update]:
    rows = await tx.all(
        f"SELECT {_ROW} FROM work.project_update"  # noqa: S608
        " WHERE org_id = :org AND project_id = :p AND (CAST(:at AS timestamptz) IS NULL"
        "      OR (at, id) < (CAST(:at AS timestamptz), CAST(:id AS uuid)))"
        " ORDER BY at DESC, id DESC LIMIT :limit",
        org=org_of(tx), p=project_id, limit=limit,
        at=before[0] if before else None, id=before[1] if before else None,
    )  # fmt: skip
    return [read(Update, r) for r in rows]
