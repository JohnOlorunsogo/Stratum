"""Hours, budgets and what can be billed, over many projects, for the dashboards of owners and
administrators.

What is about one person here never leaves Core: it is added up by team first.
"""

from collections import defaultdict
from collections.abc import Collection, Sequence
from datetime import date
from typing import Literal
from uuid import UUID

from pydantic import BaseModel

from core.kit.db import Tx
from core.time_budget import billing, budgets, rates
from core.time_budget.base import org_of, read
from core.work.public import ProjectFacts


class PersonHours(BaseModel):
    user_id: UUID
    billable_seconds: int
    other_seconds: int


# Of all the time someone has in a week, the part that is furthest behind
SheetStanding = Literal["open", "submitted", "approved"]


class BudgetUse(BaseModel):
    project_id: UUID
    percent: int
    # Null when it is counted in hours
    currency: str | None
    used_minor: int | None
    amount_minor: int | None


class ClientBill(BaseModel):
    client_id: UUID | None
    client: str | None
    currency: str
    amount_minor: int


async def hours(tx: Tx, ids: Collection[UUID], first: date, last: date) -> list[PersonHours]:
    rows = await tx.all(
        "SELECT user_id, coalesce(sum(seconds) FILTER (WHERE billable), 0) AS billable_seconds,"
        "   coalesce(sum(seconds) FILTER (WHERE NOT billable), 0) AS other_seconds"
        " FROM time_budget.time_entry WHERE org_id = :org AND project_id = ANY(:ids)"
        " AND worked_on BETWEEN :first AND :last GROUP BY user_id",
        org=org_of(tx), ids=list(ids), first=first, last=last,
    )  # fmt: skip
    return [read(PersonHours, r) for r in rows]


async def sheets(
    tx: Tx, ids: Collection[UUID], first: date, last: date
) -> dict[UUID, SheetStanding]:
    """Only of who logged time. Most people who log none have nothing to send."""
    rows = await tx.all(
        "SELECT user_id, CASE WHEN bool_or(state = 'open') THEN 'open'"
        "   WHEN bool_or(state = 'submitted') THEN 'submitted' ELSE 'approved' END AS standing"
        " FROM time_budget.time_entry WHERE org_id = :org AND project_id = ANY(:ids)"
        " AND worked_on BETWEEN :first AND :last GROUP BY user_id",
        org=org_of(tx), ids=list(ids), first=first, last=last,
    )  # fmt: skip
    return {r.user_id: r.standing for r in rows}


async def with_budget(tx: Tx, ids: Collection[UUID]) -> set[UUID]:
    rows = await tx.all(
        "SELECT project_id FROM time_budget.budget WHERE org_id = :org AND project_id = ANY(:ids)"
        " AND (amount_minor > 0 OR seconds > 0)",
        org=org_of(tx), ids=list(ids),
    )  # fmt: skip
    return {r.project_id for r in rows}


async def uses(tx: Tx, projects: Sequence[ProjectFacts]) -> list[BudgetUse]:
    """Of projects that have a budget. The same figures as on the page of each project."""
    found = []
    all_terms = [await rates.terms(tx, p) for p in projects]
    all_used = await budgets.uses(tx, all_terms)
    for t in all_terms:
        budget, used = await budgets.get(tx, t), all_used[t.project.id]
        money = used.time_minor + used.expense_minor if budget.amount_minor else None
        of, whole = (
            (money, budget.amount_minor) if money is not None else (used.seconds, budget.seconds)
        )
        if whole:
            found.append(
                BudgetUse(
                    project_id=t.project.id, percent=max(of * 100 // whole, 0), used_minor=money,
                    currency=t.currency if money is not None else None,
                    amount_minor=budget.amount_minor,
                )
            )  # fmt: skip
    return found


async def to_bill(tx: Tx, projects: Sequence[ProjectFacts], through: date) -> list[ClientBill]:
    """Approved and not billed yet, by client. The largest first."""
    sums: dict[tuple[UUID | None, str | None, str], int] = defaultdict(int)
    for p in projects:
        t = await rates.terms(tx, p)
        found = await billing.waiting(tx, t, through)
        if t.currency:
            sums[p.client_id, p.client_name, t.currency] += found.time_minor + found.expense_minor
    return sorted(
        (
            ClientBill(client_id=c, client=name, currency=currency, amount_minor=n)
            for (c, name, currency), n in sums.items()
            if n
        ),
        key=lambda b: (b.currency, -b.amount_minor, b.client or ""),
    )
