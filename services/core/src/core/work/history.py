"""Who changed what, from which value to which. Saved with the change itself, and never altered.

Events carry only the names of changed fields. The values stay here, behind project permissions.
"""

from collections.abc import Sequence
from datetime import datetime
from typing import Any, NamedTuple
from uuid import UUID

from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, JsonValue
from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncEngine

from core.kit.db import Tx
from core.work.base import columns, org_of, read


class Changed(NamedTuple):
    field: str
    before: Any = None
    after: Any = None


class Change(BaseModel):
    """One field of one change. Entries saved together share the same moment and person."""

    id: UUID
    at: datetime
    actor_id: UUID | None
    field: str
    before: JsonValue
    after: JsonValue


_ADD = text(
    "INSERT INTO work.change (org_id, project_id, task_id, actor_id, field, before, after)"
    " VALUES (:org, :project, :task, :by, :field, :before, :after)"
).bindparams(
    bindparam("before", type_=JSONB(none_as_null=True)),
    bindparam("after", type_=JSONB(none_as_null=True)),
)


async def note(tx: Tx, project_id: UUID, task_id: UUID | None, changes: Sequence[Changed]) -> None:
    await note_all(tx, [(project_id, task_id, c) for c in changes])


async def note_all(tx: Tx, changes: Sequence[tuple[UUID, UUID | None, Changed]]) -> None:
    if not changes:
        return
    await tx.conn.execute(
        _ADD,
        [
            {
                "org": org_of(tx), "project": project, "task": task, "by": tx.user_id,
                "field": c.field, "before": jsonable_encoder(c.before),
                "after": jsonable_encoder(c.after),
            }
            for project, task, c in changes
        ],
    )  # fmt: skip


async def of_task(
    tx: Tx, task_id: UUID, *, before: tuple[datetime, UUID] | None, limit: int
) -> list[Change]:
    """Newest first."""
    rows = await tx.all(
        f"SELECT {columns(Change)} FROM work.change WHERE org_id = :org AND task_id = :task"  # noqa: S608
        " AND (CAST(:at AS timestamptz) IS NULL"
        "      OR (at, id) < (CAST(:at AS timestamptz), CAST(:id AS uuid)))"
        " ORDER BY at DESC, id DESC LIMIT :limit",
        org=org_of(tx), task=task_id, limit=limit,
        at=before[0] if before else None, id=before[1] if before else None,
    )  # fmt: skip
    return [read(Change, r) for r in rows]


async def prepare_months(engine: AsyncEngine) -> None:
    """A daily job: the table is split by month, and the next months must exist in time."""
    async with engine.begin() as conn:
        await conn.execute(text("SELECT work.prepare_change_months(12)"))
