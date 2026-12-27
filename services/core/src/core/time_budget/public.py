"""What other parts may use from the time and budget module."""

from collections.abc import Collection
from datetime import date
from uuid import UUID

from pydantic import BaseModel

from core.kit.db import Module
from core.kit.mine import Mine, mine
from core.kit.runtime import Runtime
from core.time_budget.happenings import (
    SHEET_APPROVED,
    SHEET_RETURNED,
    SHEET_SUBMITTED,
    THRESHOLD_REACHED,
)
from core.time_budget.taking import TAKING

__all__ = [
    "SHEET_APPROVED",
    "SHEET_RETURNED",
    "SHEET_SUBMITTED",
    "TAKING",
    "THRESHOLD_REACHED",
    "SheetFacts",
    "about_person",
    "sheet_facts",
]  # fmt: skip


class SheetFacts(BaseModel):
    id: UUID
    user_id: UUID
    project_id: UUID
    week_on: date


async def sheet_facts(run: Runtime, org_id: UUID, ids: Collection[UUID]) -> dict[UUID, SheetFacts]:
    """Show them only to whose time it is, and to who approves time in the project."""
    if not ids:
        return {}
    async with run.db.transaction(Module.TIME_BUDGET, org_id=org_id) as tx:
        rows = await tx.all(
            "SELECT id, user_id, project_id, week_on FROM time_budget.timesheet"
            " WHERE org_id = :org AND id = ANY(:ids)",
            org=org_id, ids=list(ids),
        )  # fmt: skip
    return {r.id: SheetFacts.model_validate(r, from_attributes=True) for r in rows}


async def about_person(run: Runtime, org_id: UUID, user_id: UUID) -> Mine:
    """For their own copy."""
    return await mine(run, Module.TIME_BUDGET, org_id, user_id, _MINE)


_MINE = {
    "hours": (
        "SELECT worked_on, seconds, billable, note, state, project_id, task_id, created_at"
        " FROM time_budget.time_entry WHERE org_id = :org AND user_id = :who ORDER BY worked_on, id"
    ),
    "expenses": (
        "SELECT spent_on, description, amount_minor, currency, billable, approved_at, project_id"
        " FROM time_budget.expense WHERE org_id = :org AND user_id = :who ORDER BY spent_on, id"
    ),
    "weeks": (
        "SELECT week_on, project_id, state, submitted_at, decided_at, reason"
        " FROM time_budget.timesheet WHERE org_id = :org AND user_id = :who"
        " ORDER BY week_on, project_id"
    ),
}
