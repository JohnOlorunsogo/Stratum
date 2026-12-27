"""What a project may cost, how much of it is used, and the levels at which people are told."""

from collections.abc import Collection, Sequence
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
from core.time_budget.rates import PRICE, Kind, Terms, amount, pricing, terms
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
    counted = "true" if t.kind == "non_billable" else "billable"
    row = await tx.one(
        f"WITH e AS (SELECT e.seconds, e.billable, e.state, {PRICE} AS price"  # noqa: S608
        "   FROM time_budget.time_entry e WHERE e.org_id = :org AND e.project_id = :p)"
        " SELECT coalesce(sum(seconds), 0) AS seconds,"
        "   coalesce(sum(seconds) FILTER (WHERE billable), 0) AS billable_seconds,"
        "   coalesce(sum(seconds) FILTER (WHERE state = 'approved'), 0) AS approved_seconds,"
        f"  coalesce(sum({amount('price')}) FILTER (WHERE {counted}), 0) AS time_minor,"
        f"  coalesce(sum(seconds) FILTER (WHERE {counted} AND price IS NULL), 0)"
        "     AS unpriced_seconds,"
        "   (SELECT coalesce(sum(x.amount_minor), 0) FROM time_budget.expense x"
        "    WHERE x.org_id = :org AND x.project_id = :p AND (x.billable OR :all)) AS expense_minor"
        " FROM e",
        org=org_of(tx), p=t.project.id, all=t.kind == "non_billable", **pricing(t),
    )  # fmt: skip
    assert row is not None  # noqa: S101
    return Use(**{f: int(getattr(row, f)) for f in Use.model_fields})


async def put(
    tx: Tx, t: Terms, version: int, *, kind: Kind, currency: str, amount_minor: int | None,
    seconds: int | None, thresholds: Collection[int],
) -> None:  # fmt: skip
    org, p = org_of(tx), t.project.id
    # Two people who both save the first one wait here for each other
    await tx.run("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))", k=f"budget:{org}:{p}")
    now = await get(tx, t)
    if now.version != version:
        raise Stale(now, now.version)
    if await tx.value(
        "SELECT EXISTS (SELECT FROM time_budget.time_entry WHERE org_id = :org"
        "   AND project_id = :p AND currency <> :currency)"
        " OR EXISTS (SELECT FROM time_budget.expense WHERE org_id = :org AND project_id = :p"
        "   AND currency <> :currency)",
        org=org, p=p, currency=currency,
    ):  # fmt: skip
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
            event.type == PROJECT_CHANGED.name and "client_id" in event.data["changed"]
        ):
            ids = [UUID(event.partitionkey)]
        else:
            return
        found = await project_facts(self.runtime, event.orgid, ids)
        for project_id in ids:
            if project := found.get(project_id):
                await look(tx, await terms(tx, project))
