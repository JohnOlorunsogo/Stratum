"""Clients: the companies that projects are for, and whom to talk to there."""

from collections.abc import Sequence
from typing import Annotated
from uuid import UUID, uuid7

from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from core.kit import audit, events
from core.kit.db import Tx
from core.kit.errors import Problem, not_found
from core.kit.events import EventData
from core.work.base import Stale, org_of, read
from core.work.happenings import CLIENT_CHANGED

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Currency = Annotated[str, Field(pattern=r"^[A-Z]{3}$", description="ISO 4217, such as EUR")]


class Contact(BaseModel):
    name: Name
    email: Annotated[str, Field(max_length=254, pattern=r"^[^@\s]+@[^@\s]+$")] | None = None
    phone: Annotated[str, Field(max_length=40, pattern=r"^[+0-9][-+0-9 ().x]*$")] | None = None


class Client(BaseModel):
    id: UUID
    name: str
    currency: str
    contacts: list[Contact]
    version: int


_CLIENT = (
    "SELECT c.id, c.name, c.currency, c.version, coalesce((SELECT jsonb_agg("
    "   jsonb_build_object('name', k.name, 'email', k.email, 'phone', k.phone)"
    "   ORDER BY k.position)"
    " FROM work.client_contact k WHERE k.org_id = c.org_id AND k.client_id = c.id), '[]')"
    " AS contacts FROM work.client c WHERE c.org_id = :org"
)


async def by_name(
    tx: Tx, *, q: str | None, after: tuple[str, UUID] | None, limit: int
) -> list[Client]:
    rows = await tx.all(
        f"{_CLIENT} AND (CAST(:q AS text) IS NULL OR strpos(lower(c.name), :q) > 0)"
        " AND (CAST(:name AS text) IS NULL"
        "      OR (lower(c.name), c.id) > (lower(:name), CAST(:id AS uuid)))"
        " ORDER BY lower(c.name), c.id LIMIT :limit",
        org=org_of(tx), q=q.lower() if q else None, limit=limit,
        name=after[0] if after else None, id=after[1] if after else None,
    )  # fmt: skip
    return [read(Client, r) for r in rows]


async def get(tx: Tx, client_id: UUID) -> Client:
    row = await tx.one(f"{_CLIENT} AND c.id = :id", org=org_of(tx), id=client_id)
    if row is None:
        raise not_found()
    return read(Client, row)


async def project_ids(tx: Tx, client_id: UUID) -> list[UUID]:
    rows = await tx.all(
        "SELECT id FROM work.project"
        " WHERE org_id = :org AND client_id = :c AND deleted_at IS NULL",
        org=org_of(tx), c=client_id,
    )  # fmt: skip
    return [r.id for r in rows]


async def create(tx: Tx, name: str, currency: str, contacts: Sequence[Contact]) -> Client:
    client_id = uuid7()
    await _save(
        tx, "INSERT INTO work.client (org_id, id, name, currency, created_by)"
        " VALUES (:org, :id, :name, :currency, :by)",
        id=client_id, name=name, currency=currency, by=tx.user_id,
    )  # fmt: skip
    await _put_contacts(tx, client_id, contacts)
    await _told(tx, client_id, 1, "client.created", [])
    return await get(tx, client_id)


async def change(
    tx: Tx, client_id: UUID, version: int, name: str, currency: str, contacts: Sequence[Contact]
) -> Client:
    """Raises Stale when someone else changed the client first."""
    if not await tx.value(
        "SELECT true FROM work.client WHERE org_id = :org AND id = :id FOR UPDATE",
        org=org_of(tx), id=client_id,
    ):  # fmt: skip
        raise not_found()
    now = await get(tx, client_id)
    if now.version != version:
        raise Stale(now, now.version)
    wanted = {"name": name, "currency": currency, "contacts": list(contacts)}
    fields = [f for f, value in wanted.items() if getattr(now, f) != value]
    if not fields:
        return now
    await _save(
        tx, "UPDATE work.client SET name = :name, currency = :currency, version = version + 1"
        " WHERE org_id = :org AND id = :id",
        id=client_id, name=name, currency=currency,
    )  # fmt: skip
    if "contacts" in fields:
        await tx.run(
            "DELETE FROM work.client_contact WHERE org_id = :org AND client_id = :id",
            org=org_of(tx), id=client_id,
        )  # fmt: skip
        await _put_contacts(tx, client_id, contacts)
    await _told(tx, client_id, version + 1, "client.changed", fields)
    return await get(tx, client_id)


async def remove(tx: Tx, client_id: UUID) -> None:
    now = await get(tx, client_id)
    try:
        await tx.run(
            "DELETE FROM work.client WHERE org_id = :org AND id = :id", org=org_of(tx), id=client_id
        )
    except IntegrityError as e:
        raise Problem(409, "client_in_use", "This client still has projects") from e
    await _told(tx, client_id, now.version + 1, "client.removed", [])


async def _save(tx: Tx, sql: str, **values: object) -> None:
    try:
        await tx.run(sql, org=org_of(tx), **values)
    except IntegrityError as e:
        if "client_name" in str(e.orig):
            raise Problem(409, "name_taken", "Another client has this name") from e
        raise


async def _put_contacts(tx: Tx, client_id: UUID, contacts: Sequence[Contact]) -> None:
    if contacts:
        await tx.conn.execute(
            text(
                "INSERT INTO work.client_contact (org_id, client_id, position, name, email, phone)"
                " VALUES (:org, :client, :position, :name, :email, :phone)"
            ),
            [
                {"org": org_of(tx), "client": client_id, "position": i, **c.model_dump()}
                for i, c in enumerate(contacts)
            ],
        )


async def _told(
    tx: Tx, client_id: UUID, version: int, action: audit.Action, fields: list[str]
) -> None:
    await events.emit(
        tx, CLIENT_CHANGED, subject=client_id, key=client_id,
        data=EventData(version=version, changed=fields),
    )  # fmt: skip
    # The names of the fields only: a contact's address has no place on a log that is kept
    await audit.record(tx, action, target=client_id, kind="client", fields=",".join(fields) or None)
