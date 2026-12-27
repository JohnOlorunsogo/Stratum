"""How the system is, and what operators did."""

from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query
from pydantic import BaseModel

from core.console.organizations import Done, done
from core.console.staff import Me
from core.console.store import Kept

router = APIRouter(prefix="/api", tags=["system"])

# Neither runs nor fails for this long: Background is down
SILENT = 180


class Job(BaseModel):
    name: str
    ran_at: datetime | None
    # Since when it has kept failing
    failed_at: datetime | None
    error: str | None
    silent: bool


class ReaderState(BaseModel):
    name: str
    # Events it has yet to handle
    behind: int
    # Events that kept failing. They are tried again every five minutes, except for the live feed,
    # which lets them go after a day
    held: int
    moved_at: datetime


class AuditCheck(BaseModel):
    checked_at: datetime
    records: int
    broken: int


class Health(BaseModel):
    good: bool
    jobs: list[Job]
    readers: list[ReaderState]
    audit: AuditCheck | None
    # Of organizations
    counts: dict[str, int]


@router.get("/health", operation_id="getHealth")
async def health(_: Me, store: Kept) -> Health:
    async with store.begin() as do:
        jobs = [
            Job.model_validate(r, from_attributes=True)
            for r in await do.all(
                "SELECT name, ran_at, failed_at, error, failed_at IS NULL AND ran_at <"
                "   now() - make_interval(secs => idle_secs + :silent) AS silent"
                " FROM events.job ORDER BY failed_at NULLS LAST, name",
                silent=SILENT,
            )
        ]
        readers = [
            ReaderState.model_validate(r, from_attributes=True)
            for r in await do.all(
                "SELECT p.reader AS name, h.position - p.position AS behind,"
                " p.updated_at AS moved_at, (SELECT count(*) FROM events.held e"
                "   WHERE e.reader = p.reader AND e.replayed_at IS NULL) AS held"
                " FROM events.reader_position p, events.log_head h ORDER BY held DESC, name"
            )
        ]
        check = await do.one(
            "SELECT checked_at, records,"
            " (SELECT count(*) FROM jsonb_object_keys(broken)) AS broken"
            " FROM platform.audit_check ORDER BY checked_at DESC LIMIT 1"
        )
        counts = await do.all(
            "SELECT status, count(*) AS n FROM identity.organization GROUP BY status"
        )
    audit = AuditCheck.model_validate(check, from_attributes=True) if check else None
    return Health(
        good=bool(jobs) and not any(j.failed_at or j.silent for j in jobs)
        and not any(r.held for r in readers) and not (audit and audit.broken),
        jobs=jobs, readers=readers, audit=audit, counts={r.status: r.n for r in counts},
    )  # fmt: skip


@router.get("/log", operation_id="readLog")
async def read_log(
    _: Me, store: Kept, before: Annotated[UUID | None, Query()] = None
) -> list[Done]:
    """What operators did, newest first."""
    async with store.begin() as do:
        return await done(do, before=before)
