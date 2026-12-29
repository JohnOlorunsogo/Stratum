"""What a project may cost, how much of it is used, and the levels at which people are told."""

from collections import defaultdict
from collections.abc import Collection, Iterable, Sequence
from datetime import datetime
from uuid import UUID

from pydantic import BaseModel

from core.kit import audit, events
from core.kit.db import Module, Tx
from core.kit.errors import Problem
from core.kit.events import Envelope, EventData, Reader
from core.kit.runtime import Runtime
from core.time_budget.base import Stale, org_of
from core.time_budget.happenings import (
    BUDGET_CHANGED,
    EXPENSE_CHANGED,
    RATES_CHANGED,
    THRESHOLD_REACHED,
    TIME_CHANGED,
    ThresholdData,
)
from core.time_budget.rates import (
    BY_CARD,
    FIXED,
    Kind,
    Terms,
    amount,
    currency_in_use,
    pricing,
    terms,
)
from core.work.public import PROJECT_CHANGED, project_facts

USUAL = (80, 100)


class Threshold(BaseModel):
    percent: int
    reached_at: datetime | None


class Budget(BaseModel):
    """In money, in hours, or not agreed yet. Version 0 means nothing was saved so far."""

    kind: Kind
    currency: str | None
    amount_minor: int | None
    seconds: int | None
    thresholds: list[Threshold]
    version: int


class Use(BaseModel):
    seconds: int
    billable_seconds: int
    approved_seconds: int
    # Billable time and expenses, or all of them on a project that nobody pays for
    time_minor: int
    expense_minor: int
    # Counted in hours but not in money, because no rate fits
    unpriced_seconds: int


async def get(tx: Tx, t: Terms) -> Budget:
    values = {"org": org_of(tx), "p": t.project.id}
    row = await tx.one(
        "SELECT amount_minor, seconds, version FROM time_budget.budget"
        " WHERE org_id = :org AND project_id = :p",
        **values,
    )
    levels = await tx.all(
        "SELECT percent, reached_at FROM time_budget.budget_threshold"
        " WHERE org_id = :org AND project_id = :p ORDER BY percent",
        **values,
    )
    return Budget(
        kind=t.kind, currency=t.currency, version=row.version if row else 0,
        amount_minor=row.amount_minor if row else None, seconds=row.seconds if row else None,
        thresholds=[Threshold(percent=r.percent, reached_at=r.reached_at) for r in levels]
        if row
        else [Threshold(percent=p, reached_at=None) for p in USUAL],
    )  # fmt: skip


async def use(tx: Tx, t: Terms) -> Use:
    return (await uses(tx, [t]))[t.project.id]


async def uses(tx: Tx, many: Iterable[Terms]) -> dict[UUID, Use]:
    alike = defaultdict(list)
    for t in many:
        alike[t.cards, t.kind == "non_billable"].append(t)
    found: dict[UUID, Use] = {}
    for (_, everything), group in alike.items():
        found |= await _uses(tx, group, everything)
    return found


async def _uses(tx: Tx, group: Sequence[Terms], everything: bool) -> dict[UUID, Use]:
    """Of projects with the same cards. Finding what a card says is most of the work, so it is done
    once for all hours of one person on one day."""
    counted = "true" if everything else "billable"
    rows = await tx.all(
        "WITH f AS (SELECT e.org_id, e.project_id, e.user_id, e.worked_on, e.seconds,"  # noqa: S608
        f"    e.billable, e.state, {FIXED} AS fixed FROM time_budget.time_entry e"
        "   WHERE e.org_id = :org AND e.project_id = ANY(:ids)),"
        " n AS (SELECT f.*, row_number() OVER (PARTITION BY user_id, worked_on, fixed IS NULL)"
        "     AS nth FROM f),"
        " e AS (SELECT project_id, seconds, billable, state, coalesce(fixed,"
        f"    max(CASE WHEN nth = 1 AND fixed IS NULL THEN {BY_CARD} END)"
        "       OVER (PARTITION BY user_id, worked_on, fixed IS NULL)) AS price FROM n e)"
        " SELECT project_id, sum(seconds) AS seconds,"
        "   coalesce(sum(seconds) FILTER (WHERE billable), 0) AS billable_seconds,"
        "   coalesce(sum(seconds) FILTER (WHERE state = 'approved'), 0) AS approved_seconds,"
        f"  coalesce(sum({amount('price')}) FILTER (WHERE {counted}), 0) AS time_minor,"
        f"  coalesce(sum(seconds) FILTER (WHERE {counted} AND price IS NULL), 0)"
        "     AS unpriced_seconds, 0 AS expense_minor FROM e GROUP BY project_id"
        " UNION ALL SELECT project_id, 0, 0, 0, 0, 0, sum(amount_minor)"
        "   FROM time_budget.expense WHERE org_id = :org AND project_id = ANY(:ids)"
        "   AND (billable OR :all) GROUP BY project_id",
        org=org_of(tx), ids=[t.project.id for t in group], all=everything, **pricing(group[0]),
    )  # fmt: skip
    found = {t.project.id: dict.fromkeys(Use.model_fields, 0) for t in group}
    for r in rows:
        for f in Use.model_fields:
            found[r.project_id][f] += int(getattr(r, f))
    return {p: Use(**sums) for p, sums in found.items()}


async def put(
    tx: Tx, t: Terms, version: int, *, kind: Kind, currency: str, amount_minor: int | None,
    seconds: int | None, thresholds: Collection[int],
) -> None:  # fmt: skip
    """`t` comes from `settle`, so two people who both save the first one wait for each other."""
    org, p = org_of(tx), t.project.id
    now = await get(tx, t)
    if now.version != version:
        raise Stale(now, now.version)
    if await currency_in_use(tx, p) not in (None, currency):
        raise Problem(
            409, "currency_in_use", "Approved time or expenses are in another currency already"
        )
    await tx.run(
        "INSERT INTO time_budget.budget (org_id, project_id, kind, currency, amount_minor, seconds)"
        " VALUES (:org, :p, :kind, :currency, :amount, :seconds)"
        " ON CONFLICT (org_id, project_id) DO UPDATE SET kind = excluded.kind,"
        "   currency = excluded.currency, amount_minor = excluded.amount_minor,"
        "   seconds = excluded.seconds, version = budget.version + 1",
        org=org, p=p, kind=kind, currency=currency, amount=amount_minor, seconds=seconds,
    )  # fmt: skip
    # Levels that stay remember that they were reached, so nobody is told twice
    await tx.run(
        "DELETE FROM time_budget.budget_threshold"
        " WHERE org_id = :org AND project_id = :p AND NOT percent = ANY(:levels)",
        org=org, p=p, levels=list(thresholds),
    )  # fmt: skip
    await tx.run(
        "INSERT INTO time_budget.budget_threshold (org_id, project_id, percent)"
        " SELECT :org, :p, unnest(CAST(:levels AS int[])) ON CONFLICT DO NOTHING",
        org=org, p=p, levels=list(thresholds),
    )  # fmt: skip
    changed = [
        f
        for f, value in (
            ("kind", kind), ("currency", currency), ("amount_minor", amount_minor),
            ("seconds", seconds),
        )
        if getattr(now, f) != value
    ]  # fmt: skip
    if {x.percent for x in now.thresholds} != set(thresholds):
        changed.append("thresholds")
    await events.emit(
        tx, BUDGET_CHANGED, subject=p, key=p, data=EventData(version=version + 1, changed=changed)
    )
    await audit.record(
        tx, "budget.changed", target=p, kind="project", fields=", ".join(changed) or None
    )


async def look(tx: Tx, t: Terms) -> None:
    """Notes which levels the use has passed or fallen below, and tells of the new ones."""
    budget = await get(tx, t)
    if not budget.thresholds or not (budget.amount_minor or budget.seconds):
        return
    used = await use(tx, t)
    of, all_ = (
        (used.time_minor + used.expense_minor, budget.amount_minor)
        if budget.amount_minor
        else (used.seconds, budget.seconds)
    )
    assert all_  # noqa: S101
    past = [x.percent for x in budget.thresholds if of * 100 >= x.percent * all_]
    new = [x.percent for x in budget.thresholds if x.percent in past and not x.reached_at]
    await tx.run(
        "UPDATE time_budget.budget_threshold"
        " SET reached_at = CASE WHEN percent = ANY(:past) THEN coalesce(reached_at, now()) END"
        " WHERE org_id = :org AND project_id = :p",
        org=org_of(tx), p=t.project.id, past=past,
    )  # fmt: skip
    if new:
        # One message for the highest: 80% says nothing more to someone who is told of 100%
        await events.emit(
            tx, THRESHOLD_REACHED, subject=t.project.id, key=t.project.id,
            data=ThresholdData(version=budget.version, percent=max(new)),
        )  # fmt: skip


_MATTERS = {k.name for k in (TIME_CHANGED, EXPENSE_CHANGED, BUDGET_CHANGED, RATES_CHANGED)}


class BudgetWatch(Reader):
    """Looks at a budget again whenever something it depends on has changed."""

    name = "time_budget.watch"
    topics = ("time.events", "work.events")
    module = Module.TIME_BUDGET
    runtime: Runtime

    async def handle(self, tx: Tx, event: Envelope) -> None:
        ids: Sequence[UUID]
        if event.type == RATES_CHANGED.name and event.partitionkey == str(event.orgid):
            rows = await tx.all(
                "SELECT project_id FROM time_budget.budget WHERE org_id = :org"
                " AND (amount_minor IS NOT NULL OR seconds IS NOT NULL) ORDER BY project_id",
                org=org_of(tx),
            )  # fmt: skip
            ids = [r.project_id for r in rows]
        elif event.type in _MATTERS or (
            # Nobody looked while it was deleted
            event.type == PROJECT_CHANGED.name
            and not {"client_id", "deleted"}.isdisjoint(event.data["changed"])
        ):
            ids = [UUID(event.partitionkey)]
        else:
            return
        found = await project_facts(self.runtime, event.orgid, ids)
        for project_id in ids:
            if project := found.get(project_id):
                await look(tx, await terms(tx, project))
