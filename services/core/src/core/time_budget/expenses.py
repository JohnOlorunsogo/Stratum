"""What was spent on a project besides time."""

from datetime import date, datetime
from typing import Any
from uuid import UUID, uuid7

from pydantic import BaseModel

from core.kit import audit, events
from core.kit.db import Tx
from core.kit.errors import Problem, not_found
from core.kit.money import major
from core.time_budget.base import Stale, org_of, read
from core.time_budget.happenings import EXPENSE_CHANGED, TimeData


class Expense(BaseModel):
    id: UUID
    project_id: UUID
    user_id: UUID
    spent_on: date
    description: str
    amount_minor: int
    currency: str
    billable: bool
    # A file. Read it with the file module
    receipt_id: UUID | None
    approved_by: UUID | None
    approved_at: datetime | None
    billed: bool
    version: int


_EXPENSE = (
    "SELECT x.id, x.project_id, x.user_id, x.spent_on, x.description, x.amount_minor, x.currency,"
    " x.billable, x.receipt_id, x.approved_by, x.approved_at, x.version, EXISTS (SELECT"
    "   FROM time_budget.billing_line l WHERE l.org_id = x.org_id AND l.expense_id = x.id"
    "   AND l.live) AS billed"
    " FROM time_budget.expense x WHERE x.org_id = :org"
)
EDITABLE = ("spent_on", "description", "amount_minor", "billable", "receipt_id")


async def find(
    tx: Tx, project_id: UUID, *, user_id: UUID | None, after: tuple[date, UUID] | None, limit: int
) -> list[Expense]:
    rows = await tx.all(
        f"{_EXPENSE} AND x.project_id = :p AND (CAST(:who AS uuid) IS NULL OR x.user_id = :who)"
        " AND (CAST(:day AS date) IS NULL OR (x.spent_on, x.id) < (:day, CAST(:id AS uuid)))"
        " ORDER BY x.spent_on DESC, x.id DESC LIMIT :limit",
        org=org_of(tx), p=project_id, who=user_id, limit=limit,
        day=after[0] if after else None, id=after[1] if after else None,
    )  # fmt: skip
    return [read(Expense, r) for r in rows]


async def get(tx: Tx, expense_id: UUID, *, lock: bool = False) -> Expense:
    if lock:
        # By itself: what is read together with a lock can be from before the wait for it
        await tx.run(
            "SELECT FROM time_budget.expense WHERE org_id = :org AND id = :id FOR UPDATE",
            org=org_of(tx), id=expense_id,
        )  # fmt: skip
    row = await tx.one(f"{_EXPENSE} AND x.id = :id", org=org_of(tx), id=expense_id)
    if row is None:
        raise not_found()
    return read(Expense, row)


async def _told(tx: Tx, x: Expense, changed: list[str]) -> None:
    await events.emit(
        tx, EXPENSE_CHANGED, subject=x.id, key=x.project_id,
        data=TimeData(version=x.version, changed=changed, people=[x.user_id]),
    )  # fmt: skip


async def add(
    tx: Tx, *, project_id: UUID, currency: str, spent_on: date, description: str,
    amount_minor: int, billable: bool, receipt_id: UUID | None,
) -> Expense:  # fmt: skip
    expense_id = uuid7()
    await _unused(tx, receipt_id)
    await tx.run(
        "INSERT INTO time_budget.expense (org_id, id, project_id, user_id, spent_on, description,"
        "   amount_minor, currency, billable, receipt_id)"
        " VALUES (:org, :id, :p, :who, :day, :description, :amount, :currency, :billable,"
        "   :receipt)",
        org=org_of(tx), id=expense_id, p=project_id, who=tx.user_id, day=spent_on,
        description=description, amount=amount_minor, currency=currency, billable=billable,
        receipt=receipt_id,
    )  # fmt: skip
    made = await get(tx, expense_id)
    await _told(tx, made, ["created"])
    return made


async def _unused(tx: Tx, receipt_id: UUID | None) -> None:
    if receipt_id and await tx.value(
        "SELECT EXISTS (SELECT FROM time_budget.expense WHERE org_id = :org AND receipt_id = :id)",
        org=org_of(tx), id=receipt_id,
    ):  # fmt: skip
        raise Problem(409, "receipt_used", "This receipt is with another expense")


def _open(x: Expense) -> None:
    if x.approved_at is not None:
        raise Problem(409, "expense_locked", "This expense is approved, so it cannot be changed")


async def change(tx: Tx, expense_id: UUID, version: int, values: dict[str, Any]) -> Expense:
    now = await get(tx, expense_id, lock=True)
    if now.version != version:
        raise Stale(now, now.version)
    _open(now)
    new = {f: v for f, v in values.items() if f in EDITABLE and getattr(now, f) != v}
    if not new:
        return now
    await _unused(tx, new.get("receipt_id"))
    await tx.run(
        f"UPDATE time_budget.expense SET {', '.join(f'{f} = :{f}' for f in new)},"  # noqa: S608
        " version = version + 1 WHERE org_id = :org AND id = :id",
        org=org_of(tx), id=expense_id, **new,
    )  # fmt: skip
    after = await get(tx, expense_id)
    if tx.user_id != now.user_id:
        await audit.record(
            tx, "expense.changed", target=expense_id, kind="expense", project=str(now.project_id),
            person=str(now.user_id), fields=", ".join(new),
            before=f"{major(now.amount_minor, now.currency)} {now.currency}",
            after=f"{major(after.amount_minor, now.currency)} {now.currency}",
        )  # fmt: skip
    await _told(tx, after, list(new))
    return after


async def remove(tx: Tx, expense_id: UUID) -> Expense:
    """Returns what it was."""
    now = await get(tx, expense_id, lock=True)
    _open(now)
    # One that was billed once, on an export since cancelled, stays part of that record
    if await tx.value(
        "SELECT EXISTS (SELECT FROM time_budget.billing_line"
        " WHERE org_id = :org AND expense_id = :id)",
        org=org_of(tx), id=expense_id,
    ):  # fmt: skip
        raise Problem(409, "was_billed", "This expense is on a cancelled export. Change it instead")
    await tx.run(
        "DELETE FROM time_budget.expense WHERE org_id = :org AND id = :id",
        org=org_of(tx), id=expense_id,
    )  # fmt: skip
    await _told(tx, now.model_copy(update={"version": now.version + 1}), ["removed"])
    return now


async def approve(tx: Tx, expense_id: UUID, version: int, wanted: bool) -> Expense:
    """Or take the approval back, as long as nobody was billed for it."""
    now = await get(tx, expense_id, lock=True)
    if now.version != version:
        raise Stale(now, now.version)
    if (now.approved_at is not None) == wanted:
        return now
    if now.billed:
        raise Problem(409, "already_billed", "This expense is on a billing export")
    await tx.run(
        "UPDATE time_budget.expense SET version = version + 1,"
        " approved_by = CASE WHEN :wanted THEN CAST(:me AS uuid) END,"
        " approved_at = CASE WHEN :wanted THEN now() END WHERE org_id = :org AND id = :id",
        org=org_of(tx), id=expense_id, me=tx.user_id, wanted=wanted,
    )  # fmt: skip
    await audit.record(
        tx, "expense.approved" if wanted else "expense.reopened", target=expense_id,
        kind="expense", project=str(now.project_id),
    )  # fmt: skip
    after = await get(tx, expense_id)
    await _told(tx, after, ["approved"])
    return after
