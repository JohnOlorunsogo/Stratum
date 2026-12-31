"""The models that an organization connected: where each is, and the key that opens it.

A connection never changes. Another address or another model is another connection, for which the
key is asked again, so nobody can send a key that is already here to an address of their own.
"""

from datetime import datetime
from typing import Annotated, Literal, Self
from urllib.parse import urlsplit
from uuid import UUID, uuid7

from pydantic import AfterValidator, BaseModel, Field, SecretStr, model_validator
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from core.ai import probes
from core.ai.probes import ModelTest
from core.ai.talk import ModelError, Place
from core.kit import audit, outside
from core.kit.api import Body
from core.kit.config import Box, settings
from core.kit.db import Database, Module, Tx
from core.kit.errors import Problem, not_found
from core.kit.keys import keys

MOST = 10
_USUAL = {"anthropic": "https://api.anthropic.com", "openai": "https://api.openai.com/v1"}


def _key(key: SecretStr) -> SecretStr:
    value = key.get_secret_value()
    # It goes into a header as it is
    if not (value.isascii() and value.isprintable()) or " " in value:
        raise ValueError("a key has only letters, digits and signs")
    return key


class NewConnection(Body):
    """Either a box on the server's own network by its name, or an address with a key."""

    box: str | None = Field(default=None, min_length=1, max_length=100)
    speaks: Literal["anthropic", "openai"] | None = None
    address: str | None = Field(
        default=None, max_length=500, description="Left out: the usual one of who made the format"
    )
    model: str = Field(min_length=1, max_length=200, pattern=r"^[\x21-\x7e]+$")
    key: Annotated[SecretStr, Field(min_length=1, max_length=1000), AfterValidator(_key)] | None = (
        None
    )

    @model_validator(mode="after")
    def _one_or_the_other(self) -> Self:
        if self.box is None:
            if self.speaks is None or self.key is None:
                raise ValueError("say which format it speaks, and give its key")
        elif self.speaks is not None or self.address is not None:
            raise ValueError("the format and the address of a box are known already")
        return self


class Connection(BaseModel):
    id: UUID
    speaks: Literal["anthropic", "openai"]
    # One of the two. Where a box is, is not for customers to know
    address: str | None
    box: str | None
    model: str
    has_key: bool
    # A box that is no longer there, or no longer for this organization
    gone: bool
    # It does the work. The first one is, until another is chosen
    used: bool
    added_by: UUID
    added_at: datetime
    test: ModelTest


def boxes(org_id: UUID) -> list[Box]:
    return [b for b in settings().ai_near if org_id in b.organizations]


def _box(org_id: UUID, name: str | None, address: str) -> Box | None:
    """The one with this name, as long as it is still at the address the key was given for."""
    return next((b for b in boxes(org_id) if (b.name, b.address) == (name, address)), None)


async def address_of(new: NewConnection) -> str:
    """Of one in the cloud, checked. Asks the internet, so no transaction may be open."""
    assert new.speaks is not None  # noqa: S101
    address = (new.address or _USUAL[new.speaks]).strip().rstrip("/")
    if new.speaks == "anthropic":
        # Its own documentation shows the address with the version and without
        address = address.removesuffix("/v1")
    try:
        parts = urlsplit(address)
        plain = not (parts.query or parts.fragment or "?" in address or "#" in address)
    except ValueError:
        plain = False
    if not plain or not await outside.is_public(address):
        raise Problem(
            422, "ai_address", "This needs an https address that can be reached from the internet"
        )
    return address


_ROW = (
    "id, speaks, address, box, model, sealed_key IS NOT NULL AS has_key, used, added_by, added_at"
)


async def listed(tx: Tx) -> list[Connection]:
    assert tx.org_id is not None  # noqa: S101
    rows = await tx.all(
        f"SELECT {_ROW} FROM ai.connection WHERE org_id = :org ORDER BY id",  # noqa: S608
        org=tx.org_id,
    )
    tests = await probes.of_all(tx)
    return [
        Connection(
            id=r.id, speaks=r.speaks, address=None if r.box else r.address, box=r.box,
            model=r.model, has_key=r.has_key, used=r.used, added_by=r.added_by, added_at=r.added_at,
            gone=r.box is not None and _box(tx.org_id, r.box, r.address) is None,
            test=tests.get(r.id) or probes.UNTESTED,
        )
        for r in rows
    ]  # fmt: skip


async def add(tx: Tx, new: NewConnection, address: str | None) -> Connection:
    """`address` is the checked one, or None for a box."""
    assert tx.org_id is not None and tx.user_id is not None  # noqa: S101, PT018
    # Two at once would each find room for one more
    await tx.run("SELECT pg_advisory_xact_lock(hashtextextended(:o, 48))", o=str(tx.org_id))
    there = await listed(tx)
    if len(there) >= MOST:
        raise Problem(409, "ai_too_many", f"There can be {MOST} connections. Remove one first")
    speaks = new.speaks
    if address is None:
        box = next((b for b in boxes(tx.org_id) if b.name == new.box), None)
        if box is None:
            raise Problem(422, "ai_no_such_box", "There is no such box for your organization")
        speaks, address = box.speaks, box.address
    made = uuid7()
    await tx.run(
        "INSERT INTO ai.connection (org_id, id, speaks, address, box, model, sealed_key, added_by,"
        "  used) VALUES (:org, :id, :speaks, :address, :box, :model, :sealed, :by, :used)",
        org=tx.org_id, id=made, speaks=speaks, address=address, box=new.box, model=new.model,
        sealed=new.key and keys().seal("ai", new.key.get_secret_value().encode(), made),
        by=tx.user_id, used=not there,
    )  # fmt: skip
    await audit.record(
        tx, "ai.connected", target=made, kind="ai_connection",
        system=new.box or urlsplit(address).hostname,
    )  # fmt: skip
    await probes.ask_for(tx, made, "added")
    return next(c for c in await listed(tx) if c.id == made)


async def used(tx: Tx) -> UUID | None:
    found: UUID | None = await tx.value(
        "SELECT id FROM ai.connection WHERE org_id = :org AND used", org=tx.org_id
    )
    return found


async def use(tx: Tx, connection_id: UUID) -> Connection:
    """From now on this one does the work. Only a person ever decides that, never we when one
    fails: the other may belong to another provider, in another country."""
    await tx.run("SELECT pg_advisory_xact_lock(hashtextextended(:o, 48))", o=str(tx.org_id))
    chosen = next((c for c in await listed(tx) if c.id == connection_id), None)
    if chosen is None:
        raise not_found()
    if not chosen.used:
        await tx.run(
            "UPDATE ai.connection SET used = false WHERE org_id = :org AND used", org=tx.org_id
        )
        await tx.run(
            "UPDATE ai.connection SET used = true WHERE org_id = :org AND id = :id",
            org=tx.org_id, id=connection_id,
        )  # fmt: skip
        await audit.record(tx, "ai.model_chosen", target=connection_id, kind="ai_connection")
    return chosen.model_copy(update={"used": True})


async def try_again(tx: Tx, connection_id: UUID) -> Connection:
    # Held, so that it is not removed in between
    if not await tx.value(
        "SELECT true FROM ai.connection WHERE org_id = :org AND id = :id FOR KEY SHARE",
        org=tx.org_id, id=connection_id,
    ):  # fmt: skip
        raise not_found()
    await probes.ask_for(tx, connection_id, "asked")
    return next(c for c in await listed(tx) if c.id == connection_id)


async def remove(tx: Tx, connection_id: UUID) -> None:
    row = await tx.one(
        "DELETE FROM ai.connection WHERE org_id = :org AND id = :id RETURNING box, address",
        org=tx.org_id, id=connection_id,
    )  # fmt: skip
    if row is None:
        raise not_found()
    await audit.record(
        tx, "ai.disconnected", target=connection_id, kind="ai_connection",
        system=row.box or urlsplit(row.address).hostname,
    )  # fmt: skip


async def place(tx: Tx, connection_id: UUID) -> Place:
    """What it takes to call it. Only for core/ai/asking.py: it holds the open key."""
    assert tx.org_id is not None  # noqa: S101
    row = await tx.one(
        "SELECT speaks, address, box, model, sealed_key FROM ai.connection"
        " WHERE org_id = :org AND id = :id",
        org=tx.org_id, id=connection_id,
    )  # fmt: skip
    if row is None or (row.box is not None and _box(tx.org_id, row.box, row.address) is None):
        raise ModelError("gone")
    key = row.sealed_key and keys().unseal("ai", row.sealed_key, connection_id).decode()
    return Place(row.speaks, row.address, row.model, near=row.box is not None, key=key)


async def reseal(relay: AsyncEngine, db: Database) -> int:
    """After a new secret key: closes with it what the old one closed. Safe to run again."""
    async with relay.connect() as conn:
        there = (await conn.execute(text("SELECT org_id, id FROM ai.connection"))).all()
    done = 0
    for org_id, connection_id in there:
        async with db.transaction(Module.AI, org_id=org_id) as tx:
            sealed = await tx.value(
                "SELECT sealed_key FROM ai.connection WHERE org_id = :org AND id = :id FOR UPDATE",
                org=org_id, id=connection_id,
            )  # fmt: skip
            if sealed and (new := keys().reseal("ai", sealed, connection_id)):
                done += await tx.run(
                    "UPDATE ai.connection SET sealed_key = :new WHERE org_id = :org AND id = :id",
                    new=new, org=org_id, id=connection_id,
                )  # fmt: skip
    return done
