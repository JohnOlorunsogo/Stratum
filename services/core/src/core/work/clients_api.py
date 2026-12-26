from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query
from pydantic import Field

from core.identity.public import InOrg, OrgContext
from core.kit.api import Body, Limit, Page, conflict, decode_cursor, encode_cursor
from core.kit.errors import Problem
from core.kit.runtime import Run, Runtime
from core.work import clients
from core.work.base import Repeatable, Stale, Version, work
from core.work.clients import Client, Contact, Currency, Name
from core.work.projects import Project, Wanted
from core.work.projects_api import visible

router = APIRouter()


class NewClient(Body):
    name: Name
    currency: Currency
    contacts: list[Contact] = Field(default=[], max_length=50)


class ClientChange(Body):
    """Send only the fields to change. `contacts` is the whole list as it should be."""

    name: Name = ""
    currency: Currency = ""
    contacts: list[Contact] = Field(default=[], max_length=50)


class ClientView(Client):
    # Only those the caller may open
    projects: list[Project]
    may_change: bool


async def _member(run: Runtime, org: OrgContext) -> None:
    """Every member sees clients. Guests do not."""
    await run.authz.require_read(org.user_id, "can_list_people", f"organization:{org.org_id}")


async def _may_change(run: Runtime, org: OrgContext, client_id: UUID) -> bool:
    if org.role in ("owner", "administrator"):
        return True
    async with work(run, org) as tx:
        ids = await clients.project_ids(tx, client_id)
    return bool(await run.authz.which(org.user_id, "can_manage", [f"project:{i}" for i in ids]))


async def _view(run: Runtime, org: OrgContext, client_id: UUID) -> ClientView:
    async with work(run, org) as tx:
        client = await clients.get(tx, client_id)
    return ClientView(
        **client.model_dump(),
        projects=(await visible(run, org, Wanted(client_id=client_id), 200)).items,
        may_change=await _may_change(run, org, client_id),
    )


@router.get("/clients", operation_id="listClients")
async def list_clients(
    org: InOrg, run: Run, limit: Limit = 50, cursor: str | None = None,
    q: Annotated[str | None, Query(max_length=200, description="Part of a name")] = None,
) -> Page[Client]:  # fmt: skip
    await _member(run, org)
    after = decode_cursor(cursor, (str, UUID)) if cursor else None
    async with work(run, org) as tx:
        found = await clients.by_name(
            tx, q=q, after=(after[0], after[1]) if after else None, limit=limit + 1
        )
    items = found[:limit]
    more = len(found) > limit
    return Page(
        items=items, next_cursor=encode_cursor(items[-1].name, items[-1].id) if more else None
    )


@router.post("/clients", status_code=201, operation_id="createClient")
async def create_client(body: NewClient, org: InOrg, run: Run, once: Repeatable) -> Client:
    await _member(run, org)
    async with work(run, org) as tx:
        return await once.run(
            tx, body, Client, lambda: clients.create(tx, body.name, body.currency, body.contacts)
        )


@router.get("/clients/{client_id}", operation_id="getClient")
async def get_client(client_id: UUID, org: InOrg, run: Run) -> ClientView:
    await _member(run, org)
    return await _view(run, org, client_id)


@router.patch("/clients/{client_id}", operation_id="changeClient")
async def change_client(
    client_id: UUID, body: ClientChange, org: InOrg, run: Run, version: Version
) -> ClientView:
    """For administrators, and leads of the client's projects."""
    await _member(run, org)
    async with work(run, org) as tx:
        now = await clients.get(tx, client_id)
    if not await _may_change(run, org, client_id):
        raise Problem(403, "not_allowed", "Only administrators and leads of its projects can")
    sent = body.model_fields_set
    try:
        async with work(run, org) as tx:
            await clients.change(
                tx, client_id, version,
                body.name if "name" in sent else now.name,
                body.currency if "currency" in sent else now.currency,
                body.contacts if "contacts" in sent else now.contacts,
            )  # fmt: skip
    except Stale as e:
        raise conflict(e.current, e.version) from e
    return await _view(run, org, client_id)


@router.delete("/clients/{client_id}", status_code=204, operation_id="removeClient")
async def remove_client(client_id: UUID, org: InOrg, run: Run) -> None:
    """For administrators, once no project is for this client any more."""
    await _member(run, org)
    if org.role not in ("owner", "administrator"):
        async with work(run, org) as tx:
            await clients.get(tx, client_id)
        raise Problem(403, "not_allowed", "Your role does not allow this")
    async with work(run, org) as tx:
        await clients.remove(tx, client_id)
