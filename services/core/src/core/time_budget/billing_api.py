"""Billing exports."""

import asyncio
from collections.abc import Collection
from uuid import UUID

from fastapi import APIRouter, Response
from pydantic import BaseModel, Field

from core.identity.public import InOrg, OrgContext, names
from core.kit.api import Body, Limit, Page, decode_cursor, encode_cursor
from core.kit.errors import not_found
from core.kit.runtime import Run, Runtime
from core.time_budget import billing, rates
from core.time_budget.base import Repeatable, Worked, books, require
from core.time_budget.billing import Export, Total, Waiting
from core.time_budget.names import ProjectName, look_up
from core.time_budget.rates import Kind
from core.work.public import client_names, project_facts

router = APIRouter()


class ToBill(Waiting):
    project: ProjectName
    client: str | None
    kind: Kind
    currency: str | None


class ToBillList(BaseModel):
    items: list[ToBill]


class NewExport(Body):
    project_ids: list[UUID] = Field(min_length=1, max_length=200)
    through_on: Worked = Field(description="The last day to include")


class ExportView(Export):
    person: str
    totals: list[Total]
    projects: list[ProjectName]


@router.get("/billing", operation_id="listToBill")
async def list_to_bill(org: InOrg, run: Run, through_on: Worked) -> ToBillList:
    """What could be billed now, by project, where the caller looks after the money."""
    async with books(run, org) as tx:
        ids = await billing.projects(tx)
    seen = await run.authz.which(org.user_id, "can_view_budget", [f"project:{i}" for i in ids])
    facts = await project_facts(run, org.org_id, [i for i in ids if f"project:{i}" in seen])
    items = []
    async with books(run, org) as tx:
        for p in sorted(facts.values(), key=lambda p: (p.client_name or "", p.name, p.id)):
            t = await rates.terms(tx, p)
            found = await billing.waiting(tx, t, through_on)
            if any(found.model_dump().values()):
                items.append(
                    ToBill(
                        **found.model_dump(), kind=t.kind, currency=t.currency,
                        client=p.client_name,
                        project=ProjectName(id=p.id, code=p.code, name=p.name, archived=p.archived),
                    )
                )  # fmt: skip
    return ToBillList(items=items)


@router.post("/exports/billing", status_code=201, operation_id="exportBilling")
async def export_billing(body: NewExport, org: InOrg, run: Run, repeat: Repeatable) -> Export:
    """Marks all of it as billed, so no later export has it again."""
    ids = set(body.project_ids)
    for project_id in ids:
        await require(run, org, "can_view_budget", project_id)
    facts = await project_facts(run, org.org_id, ids)
    if facts.keys() != ids:
        raise not_found()

    async def make() -> Export:
        chosen = [await rates.settle(tx, facts[i]) for i in sorted(facts)]
        return await billing.create(tx, chosen, body.through_on)

    async with books(run, org) as tx:
        return await repeat.run(tx, body, Export, make)


async def _open_to(
    run: Runtime, org: OrgContext, found: Collection[Export], inside: dict[UUID, set[UUID]]
) -> list[Export]:
    """Those whose every project the caller looks after. Nobody has a role on a deleted project any
    more, so then it is for administrators."""
    ids = {p for e in found for p in inside[e.id]}
    facts, seen = await asyncio.gather(
        project_facts(run, org.org_id, ids),
        run.authz.which(org.user_id, "can_view_budget", [f"project:{p}" for p in sorted(ids)]),
    )
    return [
        e
        for e in found
        if all(
            f"project:{p}" in seen if p in facts else org.role in ("owner", "administrator")
            for p in inside[e.id]
        )
    ]


@router.get("/exports/billing", operation_id="listBillingExports")
async def list_billing_exports(
    org: InOrg, run: Run, limit: Limit = 50, cursor: str | None = None
) -> Page[ExportView]:
    """Newest first."""
    [before] = decode_cursor(cursor, (UUID,)) if cursor else [None]
    mine: list[Export] = []
    inside: dict[UUID, set[UUID]] = {}
    # On until the page is full, so nobody learns from a gap that there are others
    while len(mine) <= limit:
        async with books(run, org) as tx:
            found = await billing.find(tx, before=before, limit=limit + 1)
            inside |= await billing.projects_in(tx, [e.id for e in found])
        mine += await _open_to(run, org, found, inside)
        if len(found) <= limit:
            break
        before = found[-1].id
    more, mine = len(mine) > limit, mine[:limit]
    async with books(run, org) as tx:
        sums = await billing.totals(tx, [e.id for e in mine])
    n = await look_up(
        run, org, {p for e in mine for p in inside[e.id]}, people={e.created_by for e in mine}
    )
    return Page(
        items=[
            ExportView(
                **e.model_dump(), person=n.people.get(e.created_by, ""), totals=sums[e.id],
                projects=sorted(
                    (p for i in inside[e.id] if (p := n.project(i))), key=lambda p: p.name
                ),
            )
            for e in mine
        ],
        next_cursor=encode_cursor(mine[-1].id) if more else None,
    )  # fmt: skip


async def _open(run: Runtime, org: OrgContext, export_id: UUID) -> None:
    async with books(run, org) as tx:
        export = await billing.get(tx, export_id)
        inside = await billing.projects_in(tx, [export_id])
    if not await _open_to(run, org, [export], inside):
        raise not_found()


@router.get("/exports/billing/{export_id}/csv", operation_id="downloadBillingExport")
async def download_billing_export(
    export_id: UUID, org: InOrg, run: Run, detail: bool = False
) -> Response:
    """Grouped by client, project and rate, or every entry and expense with `detail`."""
    await _open(run, org, export_id)
    async with books(run, org) as tx:
        found = await billing.lines(tx, export_id)
    n = await look_up(run, org, {x.project_id for x in found})
    n.people.update(await names(run, org.org_id, {x.user_id for x in found}))
    clients = await client_names(run, org.org_id, {x.client_id for x in found if x.client_id})
    return Response(
        billing.as_csv(found, n, clients, detail=detail),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="billing.csv"'},
    )


@router.post("/exports/billing/{export_id}/cancel", status_code=204, operation_id="cancelBilling")
async def cancel_billing_export(export_id: UUID, org: InOrg, run: Run) -> None:
    """Everything on it can be exported again."""
    await _open(run, org, export_id)
    async with books(run, org) as tx:
        await billing.cancel(tx, export_id)
