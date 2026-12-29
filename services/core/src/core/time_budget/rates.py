"""What an hour costs: job roles, rate cards, and which of them a project uses."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any, Literal
from uuid import UUID, uuid7

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from core.kit import audit, events
from core.kit.db import Tx
from core.kit.errors import Problem, not_found
from core.kit.events import EventData
from core.time_budget.base import Stale, org_of, read
from core.time_budget.happenings import RATES_CHANGED
from core.work.public import ProjectFacts

Kind = Literal["fixed_price", "time_and_materials", "non_billable"]


@dataclass(frozen=True)
class Terms:
    """How a project is paid for. The project's own card speaks first, then its client's, then
    the one for everything in its currency."""

    project: ProjectFacts
    kind: Kind
    currency: str | None
    cards: tuple[UUID, ...]


async def settle(tx: Tx, project: ProjectFacts) -> Terms:
    """For whatever may be the first to fix the currency of a project: two at once would not see
    each other."""
    key = f"budget:{org_of(tx)}:{project.id}"
    await tx.run("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))", k=key)
    return await terms(tx, project)


# Of money that is already recorded. A client that changes currency later does not change that
_RECORDED = (
    "(SELECT currency FROM time_budget.time_entry"
    "   WHERE org_id = :org AND project_id = :p AND currency IS NOT NULL LIMIT 1)"
    " UNION ALL (SELECT currency FROM time_budget.expense"
    "   WHERE org_id = :org AND project_id = :p LIMIT 1)"
    " UNION ALL (SELECT currency FROM time_budget.billing_line"
    "   WHERE org_id = :org AND project_id = :p AND live LIMIT 1)"
)


async def currency_in_use(tx: Tx, project_id: UUID) -> str | None:
    found: str | None = await tx.value(f"{_RECORDED} LIMIT 1", org=org_of(tx), p=project_id)
    return found


async def terms(tx: Tx, project: ProjectFacts) -> Terms:
    org = org_of(tx)
    row = await tx.one(
        "SELECT kind, currency FROM time_budget.budget WHERE org_id = :org AND project_id = :p",
        org=org, p=project.id,
    )  # fmt: skip
    currency = (
        row.currency if row else await currency_in_use(tx, project.id) or project.client_currency
    )
    if currency is None:
        # Nothing says it, except where there is only one it could be
        only = await tx.all(
            "SELECT currency FROM time_budget.rate_card WHERE org_id = :org"
            " AND (project_id = :p OR (project_id IS NULL AND client_id IS NULL))"
            " GROUP BY currency",
            org=org, p=project.id,
        )  # fmt: skip
        currency = only[0].currency if len(only) == 1 else None
    cards = await tx.all(
        "SELECT id FROM time_budget.rate_card WHERE org_id = :org AND currency = :currency"
        " AND (project_id = :p OR client_id = :client"
        "      OR (project_id IS NULL AND client_id IS NULL))"
        " ORDER BY project_id IS NULL, client_id IS NULL",
        org=org, currency=currency, p=project.id, client=project.client_id,
    )  # fmt: skip
    kind: Kind = row.kind if row else "time_and_materials"
    return Terms(project, kind, currency, tuple(c.id for c in cards))


# The rate of entry `e`: the one it was approved or billed at, and else what the cards say now.
# A correction follows what it corrects, so the two always cancel out
_ORIGINAL = (
    "(SELECT coalesce(o.rate_minor, l.rate_minor) FROM time_budget.time_entry o"
    "   LEFT JOIN time_budget.billing_line l"
    "     ON l.org_id = o.org_id AND l.entry_id = o.id AND l.live"
    "   WHERE o.org_id = e.org_id AND o.id = e.corrects_id)"
)
FIXED = (
    "coalesce(e.rate_minor,"  # noqa: S608
    " (SELECT l.rate_minor FROM time_budget.billing_line l"
    "   WHERE l.org_id = e.org_id AND l.entry_id = e.id AND l.live),"
    f" {_ORIGINAL})"
)
BY_CARD = "time_budget.rate_for(e.org_id, CAST(:cards AS uuid[]), e.user_id, e.worked_on)"
PRICE = f"coalesce({FIXED}, {BY_CARD})"


# What entry `e` keeps from its approval on. A correction of time that has no fixed rate gets none
# either, so whatever rate comes to fit later is the same for both
KEPT = f"CASE WHEN e.corrects_id IS NULL THEN {PRICE} ELSE {_ORIGINAL} END"


def pricing(t: Terms) -> dict[str, Any]:
    return {"cards": list(t.cards)}


def amount(price: str) -> str:
    """Each entry is rounded by itself, halves away from zero, and totals add those. So a budget,
    an export and an invoice never differ by a cent."""
    return f"CAST(round(CAST({price} AS numeric) * seconds / 3600) AS bigint)"


# --- job roles --------------------------------------------------------------


class JobRole(BaseModel):
    id: UUID
    name: str
    version: int


class PersonRole(BaseModel):
    user_id: UUID
    role_id: UUID
    valid_from: date


async def roles(tx: Tx) -> list[JobRole]:
    rows = await tx.all(
        "SELECT id, name, version FROM time_budget.job_role WHERE org_id = :org"
        " ORDER BY lower(name)",
        org=org_of(tx),
    )  # fmt: skip
    return [read(JobRole, r) for r in rows]


async def person_roles(tx: Tx, user_id: UUID | None = None) -> list[PersonRole]:
    rows = await tx.all(
        "SELECT user_id, role_id, valid_from FROM time_budget.person_role WHERE org_id = :org"
        " AND (CAST(:who AS uuid) IS NULL OR user_id = :who) ORDER BY user_id, valid_from",
        org=org_of(tx), who=user_id,
    )  # fmt: skip
    return [read(PersonRole, r) for r in rows]


async def _role(tx: Tx, role_id: UUID) -> JobRole:
    row = await tx.one(
        "SELECT id, name, version FROM time_budget.job_role"
        " WHERE org_id = :org AND id = :id FOR UPDATE",
        org=org_of(tx), id=role_id,
    )  # fmt: skip
    if row is None:
        raise not_found()
    return read(JobRole, row)


async def add_role(tx: Tx, name: str) -> JobRole:
    role_id = uuid7()
    await _save_role(
        tx, "INSERT INTO time_budget.job_role (org_id, id, name) VALUES (:org, :id, :name)",
        role_id, name,
    )  # fmt: skip
    await audit.record(tx, "job_role.created", target=role_id, kind="job_role")
    return await _role(tx, role_id)


async def rename_role(tx: Tx, role_id: UUID, version: int, name: str) -> JobRole:
    now = await _role(tx, role_id)
    if now.version != version:
        raise Stale(now, now.version)
    if now.name != name:
        await _save_role(
            tx, "UPDATE time_budget.job_role SET name = :name, version = version + 1"
            " WHERE org_id = :org AND id = :id",
            role_id, name,
        )  # fmt: skip
        await audit.record(tx, "job_role.renamed", target=role_id, kind="job_role")
    return await _role(tx, role_id)


async def _save_role(tx: Tx, sql: str, role_id: UUID, name: str) -> None:
    try:
        await tx.run(sql, org=org_of(tx), id=role_id, name=name)
    except IntegrityError as e:
        raise Problem(409, "name_taken", "Another job role has this name") from e


async def remove_role(tx: Tx, role_id: UUID) -> None:
    await _role(tx, role_id)
    try:
        await tx.run(
            "DELETE FROM time_budget.job_role WHERE org_id = :org AND id = :id",
            org=org_of(tx), id=role_id,
        )  # fmt: skip
    except IntegrityError as e:
        raise Problem(409, "role_in_use", "People or rate cards still use this job role") from e
    await audit.record(tx, "job_role.removed", target=role_id, kind="job_role")


async def put_person_roles(
    tx: Tx, user_id: UUID, wanted: Sequence[tuple[UUID, date]]
) -> list[PersonRole]:
    """Every job role someone had and has, each from the day it began."""
    await tx.run(
        "DELETE FROM time_budget.person_role WHERE org_id = :org AND user_id = :who",
        org=org_of(tx), who=user_id,
    )  # fmt: skip
    if wanted:
        try:
            await tx.conn.execute(
                text(
                    "INSERT INTO time_budget.person_role (org_id, user_id, role_id, valid_from)"
                    " VALUES (:org, :who, :role, :day)"
                ),
                [{"org": org_of(tx), "who": user_id, "role": r, "day": d} for r, d in wanted],
            )
        except IntegrityError as e:
            raise Problem(422, "unknown_job_role", "There is no such job role") from e
    await audit.record(tx, "job_role.changed", target=user_id)
    await events.emit(
        tx, RATES_CHANGED, subject=user_id, key=org_of(tx),
        data=EventData(version=1, changed=["job_role"]),
    )  # fmt: skip
    return await person_roles(tx, user_id)


# --- rate cards -------------------------------------------------------------


class Rate(BaseModel):
    """For one person, for a job role, or for everyone else."""

    user_id: UUID | None
    role_id: UUID | None
    amount_minor: int
    valid_from: date


class RateCard(BaseModel):
    id: UUID
    client_id: UUID | None
    project_id: UUID | None
    currency: str
    version: int
    rates: list[Rate]


_CARD = (
    "SELECT c.id, c.client_id, c.project_id, c.currency, c.version, coalesce((SELECT jsonb_agg("
    "   jsonb_build_object('user_id', r.user_id, 'role_id', r.role_id,"
    "     'amount_minor', r.amount_minor, 'valid_from', r.valid_from)"
    "   ORDER BY r.user_id IS NULL, r.role_id IS NULL, r.user_id, r.role_id, r.valid_from)"
    " FROM time_budget.rate r WHERE r.org_id = c.org_id AND r.card_id = c.id), '[]') AS rates"
    " FROM time_budget.rate_card c WHERE c.org_id = :org"
)


async def cards(tx: Tx, ids: Sequence[UUID] | None = None) -> list[RateCard]:
    """These, in this order. Without `ids`, those of the organization and its clients: a project's
    own card is for the people who run that project."""
    if ids is None:
        rows = await tx.all(
            f"{_CARD} AND c.project_id IS NULL ORDER BY c.client_id IS NOT NULL, c.currency, c.id",
            org=org_of(tx),
        )
    else:
        rows = await tx.all(
            f"{_CARD} AND c.id = ANY(:ids) ORDER BY array_position(CAST(:ids AS uuid[]), c.id)",
            org=org_of(tx), ids=list(ids),
        )  # fmt: skip
    return [read(RateCard, r) for r in rows]


async def card(tx: Tx, card_id: UUID) -> RateCard:
    found = await cards(tx, [card_id])
    if not found:
        raise not_found()
    return found[0]


async def add_card(
    tx: Tx, *, client_id: UUID | None, project_id: UUID | None, currency: str, rates: Sequence[Rate]
) -> RateCard:
    card_id = uuid7()
    try:
        await tx.run(
            "INSERT INTO time_budget.rate_card"
            " (org_id, id, client_id, project_id, currency, created_by)"
            " VALUES (:org, :id, :client, :project, :currency, :by)",
            org=org_of(tx), id=card_id, client=client_id, project=project_id, currency=currency,
            by=tx.user_id,
        )  # fmt: skip
    except IntegrityError as e:
        raise Problem(409, "card_exists", "There is a rate card for this already") from e
    await _put_rates(tx, card_id, rates)
    return await _told(tx, card_id, ["created"])


async def change_card(tx: Tx, card_id: UUID, version: int, rates: Sequence[Rate]) -> RateCard:
    await tx.run(
        "SELECT FROM time_budget.rate_card WHERE org_id = :org AND id = :id FOR UPDATE",
        org=org_of(tx), id=card_id,
    )  # fmt: skip
    now = await card(tx, card_id)
    if now.version != version:
        raise Stale(now, now.version)
    await tx.run(
        "DELETE FROM time_budget.rate WHERE org_id = :org AND card_id = :id",
        org=org_of(tx), id=card_id,
    )  # fmt: skip
    await _put_rates(tx, card_id, rates)
    await tx.run(
        "UPDATE time_budget.rate_card SET version = version + 1 WHERE org_id = :org AND id = :id",
        org=org_of(tx), id=card_id,
    )  # fmt: skip
    return await _told(tx, card_id, ["rates"])


async def remove_card(tx: Tx, card_id: UUID) -> None:
    gone = await card(tx, card_id)
    await tx.run(
        "DELETE FROM time_budget.rate_card WHERE org_id = :org AND id = :id",
        org=org_of(tx), id=card_id,
    )  # fmt: skip
    await _tell(tx, gone, gone.version + 1, ["removed"], "rate_card.removed")


async def _put_rates(tx: Tx, card_id: UUID, rates: Sequence[Rate]) -> None:
    if not rates:
        return
    try:
        await tx.conn.execute(
            text(
                "INSERT INTO time_budget.rate"
                " (org_id, card_id, user_id, role_id, amount_minor, valid_from)"
                " VALUES (:org, :card, :user_id, :role_id, :amount_minor, :valid_from)"
            ),
            [{"org": org_of(tx), "card": card_id} | r.model_dump() for r in rates],
        )
    except IntegrityError as e:
        if "role_id" in str(e.orig) and "foreign key" in str(e.orig):
            raise Problem(422, "unknown_job_role", "There is no such job role") from e
        raise Problem(
            422, "same_day_twice", "Two rates for the same person or role begin on one day"
        ) from e


async def _told(tx: Tx, card_id: UUID, changed: list[str]) -> RateCard:
    now = await card(tx, card_id)
    await _tell(tx, now, now.version, changed, "rate_card.changed")
    return now


async def _tell(
    tx: Tx, about: RateCard, version: int, changed: list[str],
    action: Literal["rate_card.changed", "rate_card.removed"],
) -> None:  # fmt: skip
    await events.emit(
        tx, RATES_CHANGED, subject=about.id, key=about.project_id or org_of(tx),
        data=EventData(version=version, changed=changed),
    )  # fmt: skip
    await audit.record(
        tx, action, target=about.id, kind="rate_card",
        project=str(about.project_id) if about.project_id else None,
        client=str(about.client_id) if about.client_id else None,
    )  # fmt: skip
