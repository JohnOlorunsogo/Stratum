"""What goes to the people who send invoices: approved billable time and expenses, once each."""

from collections.abc import Collection, Iterable, Sequence
from datetime import date, datetime
from decimal import Decimal
from itertools import groupby
from typing import Any
from uuid import UUID, uuid7

from pydantic import BaseModel

from core.kit import audit, events, sheets
from core.kit.db import Tx
from core.kit.errors import Problem, not_found
from core.kit.events import EventData
from core.kit.money import major
from core.time_budget.base import org_of, read
from core.time_budget.happenings import BILLED
from core.time_budget.names import Names
from core.time_budget.rates import PRICE, Terms, amount, pricing


class Waiting(BaseModel):
    """What one project could be billed for now."""

    seconds: int
    time_minor: int
    expense_minor: int
    # Approved and billable, but no rate fits, so it cannot be exported yet
    unpriced_seconds: int
    # Billable, and not approved yet
    unapproved_seconds: int


class Export(BaseModel):
    id: UUID
    through_on: date
    created_by: UUID
    created_at: datetime
    cancelled_at: datetime | None


class Line(BaseModel):
    project_id: UUID
    client_id: UUID | None
    entry_id: UUID | None
    user_id: UUID
    on_day: date
    seconds: int | None
    rate_minor: int | None
    amount_minor: int
    currency: str
    note: str | None


class Total(BaseModel):
    currency: str
    amount_minor: int
    seconds: int


# Entries of one project that nobody was billed for, each with its rate. A correction of what was
# billed is billed the same way, even if the project is paid for in another way since: hours that
# cost nothing give nothing back, and on a project nobody pays for now only credits are left
_BEFORE = (
    " FROM time_budget.billing_line l"
    " WHERE l.org_id = e.org_id AND l.entry_id = e.corrects_id AND l.live"
)
_TIME = (
    f"SELECT e.id, e.user_id, e.worked_on, e.seconds, e.state, {PRICE} AS price,"  # noqa: S608
    f"  coalesce((SELECT l.rate_minor IS NULL{_BEFORE}), CAST(:fixed AS boolean)) AS free"
    " FROM time_budget.time_entry e WHERE e.org_id = :org AND e.project_id = :p AND e.billable"
    " AND e.worked_on <= :through AND NOT EXISTS (SELECT FROM time_budget.billing_line l"
    "   WHERE l.org_id = e.org_id AND l.entry_id = e.id AND l.live)"
    f" AND (NOT CAST(:unpaid AS boolean) OR EXISTS (SELECT{_BEFORE}))"
)
_WORTH = f"CASE WHEN free THEN 0 ELSE {amount('price')} END"
_EXPENSES = (
    "SELECT x.id, x.user_id, x.spent_on, x.amount_minor, x.currency FROM time_budget.expense x"
    " WHERE x.org_id = :org AND x.project_id = :p AND x.billable AND x.approved_at IS NOT NULL"
    " AND x.spent_on <= :through AND NOT EXISTS (SELECT FROM time_budget.billing_line l"
    "   WHERE l.org_id = x.org_id AND l.expense_id = x.id AND l.live)"
    " AND NOT CAST(:unpaid AS boolean)"
)


def _how(t: Terms) -> dict[str, Any]:
    return pricing(t) | {"fixed": t.kind == "fixed_price", "unpaid": t.kind == "non_billable"}


async def projects(tx: Tx) -> list[UUID]:
    """Those with anything billable that nobody was billed for."""
    rows = await tx.all(
        "SELECT DISTINCT project_id FROM time_budget.time_entry e WHERE org_id = :org"
        "   AND billable AND NOT EXISTS (SELECT FROM time_budget.billing_line l"
        "     WHERE l.org_id = e.org_id AND l.entry_id = e.id AND l.live)"
        " UNION SELECT project_id FROM time_budget.expense x WHERE org_id = :org AND billable"
        "   AND approved_at IS NOT NULL AND NOT EXISTS (SELECT FROM time_budget.billing_line l"
        "     WHERE l.org_id = x.org_id AND l.expense_id = x.id AND l.live)",
        org=org_of(tx),
    )  # fmt: skip
    return [r.project_id for r in rows]


async def waiting(tx: Tx, t: Terms, through: date) -> Waiting:
    row = await tx.one(
        f"WITH e AS ({_TIME}), x AS ({_EXPENSES})"  # noqa: S608
        " SELECT coalesce(sum(seconds) FILTER (WHERE state = 'approved'), 0) AS seconds,"
        f"  coalesce(sum({_WORTH}) FILTER (WHERE state = 'approved'), 0) AS time_minor,"
        "   coalesce(sum(seconds) FILTER"
        "     (WHERE state = 'approved' AND NOT free AND price IS NULL), 0) AS unpriced_seconds,"
        "   coalesce(sum(seconds) FILTER (WHERE state <> 'approved'), 0) AS unapproved_seconds,"
        "   (SELECT coalesce(sum(amount_minor), 0) FROM x) AS expense_minor FROM e",
        org=org_of(tx), p=t.project.id, through=through, **_how(t),
    )  # fmt: skip
    assert row is not None  # noqa: S101
    return Waiting(**{f: int(getattr(row, f)) for f in Waiting.model_fields})


async def create(tx: Tx, chosen: Sequence[Terms], through: date) -> Export:
    """All of it or nothing: time without a rate would otherwise go unbilled and unnoticed."""
    org, export_id = org_of(tx), uuid7()
    # Two at once wait here for each other, and the second finds nothing left
    await tx.run("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))", k=f"billing:{org}")
    lacking = [
        str(t.project.id) for t in chosen if (await waiting(tx, t, through)).unpriced_seconds
    ]
    if lacking:
        raise Problem(
            409, "time_without_rate", "Some approved time has no rate yet", project_ids=lacking
        )
    await tx.run(
        "INSERT INTO time_budget.billing_export (org_id, id, through_on, created_by)"
        " VALUES (:org, :id, :through, :by)",
        org=org, id=export_id, through=through, by=tx.user_id,
    )  # fmt: skip
    lines = 0
    for t in sorted(chosen, key=lambda t: t.project.id):
        values = {
            "org": org, "p": t.project.id, "through": through, "export": export_id,
            "client": t.project.client_id, "unpaid": t.kind == "non_billable",
        }  # fmt: skip
        found = await tx.run(
            f"WITH e AS ({_TIME} AND e.state = 'approved')"  # noqa: S608
            " INSERT INTO time_budget.billing_line (org_id, export_id, project_id, client_id,"
            "   entry_id, user_id, on_day, seconds, rate_minor, amount_minor, currency)"
            " SELECT :org, :export, :p, :client, id, user_id, worked_on, seconds,"
            f"  CASE WHEN NOT free THEN price END, {_WORTH}, :currency FROM e",
            currency=t.currency, **(values | _how(t)),
        )  # fmt: skip
        found += await tx.run(
            # Locked, so an approval cannot be taken back while it is being billed
            f"WITH x AS ({_EXPENSES} FOR UPDATE OF x)"  # noqa: S608
            " INSERT INTO time_budget.billing_line (org_id, export_id, project_id, client_id,"
            "   expense_id, user_id, on_day, amount_minor, currency)"
            " SELECT :org, :export, :p, :client, id, user_id, spent_on, amount_minor, currency"
            " FROM x",
            **values,
        )
        if found:
            lines += found
            await _told(tx, export_id, t.project.id, 1)
    if not lines:
        raise Problem(409, "nothing_to_bill", "Nothing approved waits to be billed")
    await audit.record(
        tx, "billing.exported", target=export_id, kind="billing", lines=str(lines),
        projects=str(len(chosen)), through=through.isoformat(),
    )  # fmt: skip
    return await get(tx, export_id)


async def _told(tx: Tx, export_id: UUID, project_id: UUID, version: int) -> None:
    await events.emit(
        tx, BILLED, subject=export_id, key=project_id, data=EventData(version=version)
    )


_EXPORT = (
    "SELECT id, through_on, created_by, created_at, cancelled_at FROM time_budget.billing_export"
    " WHERE org_id = :org"
)


async def get(tx: Tx, export_id: UUID, *, lock: bool = False) -> Export:
    row = await tx.one(
        f"{_EXPORT} AND id = :id{' FOR UPDATE' if lock else ''}", org=org_of(tx), id=export_id
    )
    if row is None:
        raise not_found()
    return read(Export, row)


async def find(tx: Tx, *, before: UUID | None, limit: int) -> list[Export]:
    rows = await tx.all(
        f"{_EXPORT} AND (CAST(:before AS uuid) IS NULL OR id < :before)"
        " ORDER BY id DESC LIMIT :limit",
        org=org_of(tx), before=before, limit=limit,
    )  # fmt: skip
    return [read(Export, r) for r in rows]


async def projects_in(tx: Tx, ids: Collection[UUID]) -> dict[UUID, set[UUID]]:
    rows = await tx.all(
        "SELECT DISTINCT export_id, project_id FROM time_budget.billing_line"
        " WHERE org_id = :org AND export_id = ANY(:ids)",
        org=org_of(tx), ids=list(ids),
    )  # fmt: skip
    found: dict[UUID, set[UUID]] = {i: set() for i in ids}
    for r in rows:
        found[r.export_id].add(r.project_id)
    return found


async def totals(tx: Tx, ids: Collection[UUID]) -> dict[UUID, list[Total]]:
    rows = await tx.all(
        "SELECT export_id, currency, sum(amount_minor) AS amount_minor,"
        "   coalesce(sum(seconds), 0) AS seconds FROM time_budget.billing_line"
        " WHERE org_id = :org AND export_id = ANY(:ids) GROUP BY 1, 2 ORDER BY 1, 2",
        org=org_of(tx), ids=list(ids),
    )  # fmt: skip
    found: dict[UUID, list[Total]] = {i: [] for i in ids}
    for r in rows:
        found[r.export_id].append(
            Total(currency=r.currency, amount_minor=int(r.amount_minor), seconds=int(r.seconds))
        )
    return found


async def lines(tx: Tx, export_id: UUID) -> list[Line]:
    rows = await tx.all(
        "SELECT l.project_id, l.client_id, l.entry_id, l.user_id, l.on_day, l.seconds,"
        "   l.rate_minor, l.amount_minor, l.currency, coalesce(e.note, x.description) AS note"
        " FROM time_budget.billing_line l"
        " LEFT JOIN time_budget.time_entry e ON e.org_id = l.org_id AND e.id = l.entry_id"
        " LEFT JOIN time_budget.expense x ON x.org_id = l.org_id AND x.id = l.expense_id"
        " WHERE l.org_id = :org AND l.export_id = :id"
        " ORDER BY l.client_id, l.project_id, l.entry_id IS NULL, l.rate_minor DESC NULLS LAST,"
        "   l.on_day, l.id",
        org=org_of(tx), id=export_id,
    )  # fmt: skip
    return [read(Line, r) for r in rows]


async def cancel(tx: Tx, export_id: UUID) -> None:
    """Frees everything on it for the next export. The record of it stays."""
    if (await get(tx, export_id, lock=True)).cancelled_at is not None:
        return
    # What puts something on it right went out at the same rate. Freed, it could cost another
    if await tx.value(
        "SELECT EXISTS (SELECT FROM time_budget.billing_line l"
        " JOIN time_budget.time_entry c ON c.org_id = l.org_id AND c.corrects_id = l.entry_id"
        " JOIN time_budget.billing_line later"
        "   ON later.org_id = c.org_id AND later.entry_id = c.id AND later.live"
        " WHERE l.org_id = :org AND l.export_id = :id AND later.export_id <> :id)",
        org=org_of(tx), id=export_id,
    ):  # fmt: skip
        raise Problem(
            409, "corrected_since", "A later export corrects this one, so cancel that one first"
        )
    await tx.run(
        "UPDATE time_budget.billing_line SET live = false WHERE org_id = :org AND export_id = :id",
        org=org_of(tx), id=export_id,
    )  # fmt: skip
    await tx.run(
        "UPDATE time_budget.billing_export SET cancelled_at = now(), cancelled_by = :me"
        " WHERE org_id = :org AND id = :id",
        org=org_of(tx), id=export_id, me=tx.user_id,
    )  # fmt: skip
    for project_id in sorted((await projects_in(tx, [export_id]))[export_id]):
        await _told(tx, export_id, project_id, 2)
    await audit.record(tx, "billing.cancelled", target=export_id, kind="billing")


# --- the file ---------------------------------------------------------------


def _hours(seconds: int) -> Decimal:
    return (Decimal(seconds) / 3600).quantize(Decimal("0.0001"))


def _money(minor: int | None, currency: str) -> Decimal | None:
    return None if minor is None else major(minor, currency)


def as_csv(found: Iterable[Line], names: Names, clients: dict[UUID, str], *, detail: bool) -> str:
    """One row for each client, project and rate, or for each entry and expense."""

    def about(line: Line) -> list[str]:
        p = names.projects.get(line.project_id)
        return [
            clients.get(line.client_id, "") if line.client_id else "",
            p.code if p else "", p.name if p else "Deleted project",
            "Expense" if line.entry_id is None else "Time" if line.rate_minor is not None
            else "Time, fixed price",
        ]  # fmt: skip

    def group(line: Line) -> tuple[object, ...]:
        # By id too: two deleted projects have one name
        ids = (str(line.client_id or ""), str(line.project_id))
        return (*about(line), *ids, line.rate_minor, line.currency)

    head = ["Client", "Project code", "Project", "Kind"]
    if detail:
        return sheets.write(
            [*head, "Date", "Person", "Note", "Hours", "Rate", "Amount", "Currency"],
            [
                [
                    *about(x), x.on_day.isoformat(), names.people.get(x.user_id, ""), x.note,
                    "" if x.seconds is None else _hours(x.seconds),
                    _money(x.rate_minor, x.currency), _money(x.amount_minor, x.currency),
                    x.currency,
                ]
                for x in found
            ],
        )  # fmt: skip
    rows = []
    for _, some in groupby(sorted(found, key=lambda x: _order(group(x))), key=group):
        same = list(some)
        first = same[0]
        rows.append([
            *about(first),
            "" if first.entry_id is None else _hours(sum(x.seconds or 0 for x in same)),
            _money(first.rate_minor, first.currency),
            _money(sum(x.amount_minor for x in same), first.currency), first.currency,
        ])  # fmt: skip
    return sheets.write([*head, "Hours", "Rate", "Amount", "Currency"], rows)


def _order(key: tuple[object, ...]) -> tuple[tuple[bool, str, int], ...]:
    """Text by its letters, rates from low to high, and nothing before something."""
    return tuple(
        (k is not None, k if isinstance(k, str) else "", k if isinstance(k, int) else 0)
        for k in key
    )
