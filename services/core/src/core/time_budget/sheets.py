"""Timesheets. A person submits a week, and those who run each project approve their part."""

from collections.abc import Collection
from datetime import date, datetime, timedelta
from typing import Literal
from uuid import UUID

from pydantic import BaseModel

from core.kit import audit, events
from core.kit.db import Tx
from core.kit.errors import Problem, not_found
from core.kit.events import EventType
from core.time_budget.base import Stale, org_of, read
from core.time_budget.happenings import (
    SHEET_APPROVED,
    SHEET_RETURNED,
    SHEET_SUBMITTED,
    SHEET_WITHDRAWN,
    TimeData,
)
from core.time_budget.rates import KEPT, Terms, pricing

SheetState = Literal["submitted", "approved", "returned"]


class Sheet(BaseModel):
    id: UUID
    user_id: UUID
    project_id: UUID
    week_on: date
    state: SheetState
    submitted_at: datetime
    decided_by: UUID | None
    decided_at: datetime | None
    reason: str | None
    version: int
    seconds: int
    billable_seconds: int


_SHEET = (
    "SELECT s.id, s.user_id, s.project_id, s.week_on, s.state, s.submitted_at, s.decided_by,"
    " s.decided_at, s.reason, s.version, coalesce(e.seconds, 0) AS seconds,"
    " coalesce(e.billable, 0) AS billable_seconds FROM time_budget.timesheet s"
    " LEFT JOIN LATERAL (SELECT sum(t.seconds) AS seconds,"
    "     sum(t.seconds) FILTER (WHERE t.billable) AS billable FROM time_budget.time_entry t"
    "   WHERE t.org_id = s.org_id AND t.timesheet_id = s.id) e ON true"
    " WHERE s.org_id = :org"
)


async def of_week(tx: Tx, user_id: UUID, week_on: date) -> list[Sheet]:
    rows = await tx.all(
        f"{_SHEET} AND s.user_id = :who AND s.week_on = :week ORDER BY s.submitted_at, s.id",
        org=org_of(tx), who=user_id, week=week_on,
    )  # fmt: skip
    return [read(Sheet, r) for r in rows]


async def waiting_projects(tx: Tx) -> list[UUID]:
    rows = await tx.all(
        "SELECT DISTINCT project_id FROM time_budget.timesheet"
        " WHERE org_id = :org AND state = 'submitted'",
        org=org_of(tx),
    )  # fmt: skip
    return [r.project_id for r in rows]


async def waiting(
    tx: Tx, projects: Collection[UUID], *, after: tuple[date, UUID] | None, limit: int
) -> list[Sheet]:
    """Oldest week first."""
    rows = await tx.all(
        f"{_SHEET} AND s.state = 'submitted' AND s.project_id = ANY(:projects)"
        " AND (CAST(:week AS date) IS NULL OR (s.week_on, s.id) > (:week, CAST(:id AS uuid)))"
        " ORDER BY s.week_on, s.id LIMIT :limit",
        org=org_of(tx), projects=list(projects), limit=limit,
        week=after[0] if after else None, id=after[1] if after else None,
    )  # fmt: skip
    return [read(Sheet, r) for r in rows]


async def get(tx: Tx, sheet_id: UUID) -> Sheet:
    row = await tx.one(f"{_SHEET} AND s.id = :id", org=org_of(tx), id=sheet_id)
    if row is None:
        raise not_found()
    return read(Sheet, row)


async def _told(tx: Tx, kind: EventType[TimeData], sheet: Sheet) -> None:
    await events.emit(
        tx, kind, subject=sheet.id, key=sheet.project_id,
        data=TimeData(version=sheet.version, changed=["state"], people=[sheet.user_id]),
    )  # fmt: skip


async def submit(
    tx: Tx, user_id: UUID, week_on: date, *, only: Collection[UUID] | None = None
) -> list[Sheet]:
    """Every open entry of the week, or `only` these, goes to the approvers of its project. It
    joins what already waits there."""
    # Locked, so none of them moves to another project before it is sent
    found = await tx.all(
        "SELECT project_id FROM time_budget.time_entry WHERE org_id = :org"
        " AND user_id = :who AND state = 'open' AND worked_on BETWEEN :first AND :last"
        " AND (CAST(:only AS uuid[]) IS NULL OR id = ANY(:only)) ORDER BY id FOR UPDATE",
        org=org_of(tx), who=user_id, first=week_on, last=week_on + timedelta(days=6),
        only=None if only is None else list(only),
    )  # fmt: skip
    sent = []
    for project_id in sorted({r.project_id for r in found}):
        sheet_id = await tx.value(
            "INSERT INTO time_budget.timesheet (org_id, user_id, project_id, week_on)"
            " VALUES (:org, :who, :p, :week)"
            " ON CONFLICT (org_id, user_id, project_id, week_on) WHERE state <> 'approved'"
            " DO UPDATE SET state = 'submitted', submitted_at = now(), decided_by = NULL,"
            "   decided_at = NULL, reason = NULL, version = timesheet.version + 1"
            " RETURNING id",
            org=org_of(tx), who=user_id, p=project_id, week=week_on,
        )  # fmt: skip
        await tx.run(
            "UPDATE time_budget.time_entry SET state = 'submitted', timesheet_id = :sheet,"
            " version = version + 1 WHERE org_id = :org AND user_id = :who AND project_id = :p"
            " AND state = 'open' AND worked_on BETWEEN :first AND :last"
            " AND (CAST(:only AS uuid[]) IS NULL OR id = ANY(:only))",
            org=org_of(tx), who=user_id, p=project_id, sheet=sheet_id, first=week_on,
            last=week_on + timedelta(days=6), only=None if only is None else list(only),
        )  # fmt: skip
        sheet = await get(tx, sheet_id)
        await _told(tx, SHEET_SUBMITTED, sheet)
        sent.append(sheet)
    return sent


async def _reopen(tx: Tx, sheet_id: UUID, *, made_by: UUID | None = None) -> int:
    return await tx.run(
        "UPDATE time_budget.time_entry SET state = 'open', timesheet_id = NULL,"
        " version = version + 1 WHERE org_id = :org AND timesheet_id = :sheet"
        " AND (CAST(:by AS uuid) IS NULL OR created_by = :by)",
        org=org_of(tx), sheet=sheet_id, by=made_by,
    )  # fmt: skip


async def withdraw(tx: Tx, user_id: UUID, week_on: date) -> None:
    """Take back what nobody has decided on yet. What an approver put right stays with them."""
    rows = await tx.all(
        "SELECT id FROM time_budget.timesheet WHERE org_id = :org AND user_id = :who"
        " AND week_on = :week AND state = 'submitted' ORDER BY project_id FOR UPDATE",
        org=org_of(tx), who=user_id, week=week_on,
    )  # fmt: skip
    taken = 0
    for r in rows:
        sheet = await get(tx, r.id)
        back = await _reopen(tx, r.id, made_by=user_id)
        if not back:
            continue
        taken += back
        # Its version moves on even if it stays, because an approver has seen another one
        await tx.run(
            "UPDATE time_budget.timesheet SET version = version + 1"
            " WHERE org_id = :org AND id = :id",
            org=org_of(tx), id=r.id,
        )  # fmt: skip
        await tx.run(
            "DELETE FROM time_budget.timesheet s WHERE org_id = :org AND id = :id"
            " AND NOT EXISTS (SELECT FROM time_budget.time_entry e"
            "   WHERE e.org_id = s.org_id AND e.timesheet_id = s.id)",
            org=org_of(tx), id=r.id,
        )  # fmt: skip
        await _told(tx, SHEET_WITHDRAWN, sheet.model_copy(update={"version": sheet.version + 1}))
    if not taken:
        raise Problem(409, "nothing_to_withdraw", "Nothing of this week waits for approval")


async def decide(
    tx: Tx, sheet_id: UUID, version: int, terms: Terms, *, approve: bool,
    reason: str | None = None,
) -> Sheet:  # fmt: skip
    """Only what the approver has seen: anything added since raises Stale. Approved time keeps the
    rate it has now. Without one it takes the first that comes to fit it."""
    row = await tx.one(
        "SELECT state, version FROM time_budget.timesheet"
        " WHERE org_id = :org AND id = :id FOR UPDATE",
        org=org_of(tx), id=sheet_id,
    )  # fmt: skip
    if row is None:
        raise not_found()
    if row.version != version:
        raise Stale(await get(tx, sheet_id), row.version)
    if row.state != "submitted":
        raise Problem(409, "already_decided", "This timesheet does not wait for approval")
    if approve:
        await tx.run(
            "UPDATE time_budget.time_entry t SET state = 'approved', version = t.version + 1,"  # noqa: S608
            "   rate_minor = p.price, currency = CASE WHEN p.price IS NOT NULL THEN :currency END"
            f" FROM (SELECT e.id, {KEPT} AS price FROM time_budget.time_entry e"
            "        WHERE e.org_id = :org AND e.timesheet_id = :sheet) p"
            " WHERE t.org_id = :org AND t.id = p.id",
            org=org_of(tx), sheet=sheet_id, currency=terms.currency, **pricing(terms),
        )  # fmt: skip
    else:
        await _reopen(tx, sheet_id)
    await tx.run(
        "UPDATE time_budget.timesheet SET state = :state, decided_by = :me, decided_at = now(),"
        " reason = :reason, version = version + 1 WHERE org_id = :org AND id = :id",
        org=org_of(tx), id=sheet_id, me=tx.user_id, reason=reason,
        state="approved" if approve else "returned",
    )  # fmt: skip
    sheet = await get(tx, sheet_id)
    await _told(tx, SHEET_APPROVED if approve else SHEET_RETURNED, sheet)
    await audit.record(
        tx, "timesheet.approved" if approve else "timesheet.returned", target=sheet_id,
        kind="timesheet", project=str(sheet.project_id), person=str(sheet.user_id),
        week=sheet.week_on.isoformat(),
    )  # fmt: skip
    return sheet
