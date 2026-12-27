"""What an organization has here, and how much of it is taken."""

from uuid import UUID

from core.kit.db import Tx
from core.kit.errors import not_found
from core.kit.plans import Standing, What


def _org(tx: Tx) -> UUID:
    assert tx.org_id is not None  # noqa: S101
    return tx.org_id


async def of(tx: Tx) -> Standing:
    row = await tx.one(
        "SELECT plan, ends_at, agreed FROM identity.organization WHERE id = :org", org=_org(tx)
    )
    if row is None:
        raise not_found()
    return Standing.of(row)


async def count(tx: Tx) -> tuple[int, int]:
    """Those who work here, and guests."""
    row = await tx.one(
        "SELECT count(*) FILTER (WHERE role <> 'guest') AS people,"
        "   count(*) FILTER (WHERE role = 'guest') AS guests"
        " FROM identity.membership WHERE org_id = :org AND ended_at IS NULL",
        org=_org(tx),
    )  # fmt: skip
    assert row is not None  # noqa: S101
    return row.people, row.guests


async def fits(tx: Tx, *, guest: bool, invited: bool = False) -> None:
    """After someone came or was invited, and before that is saved. The organization has to be
    locked, so two cannot take the last place. An open invitation takes a place when another is
    sent, so nobody is invited to a full house."""
    standing = await of(tx)
    people, guests = await count(tx)
    what: What = "guests" if guest else "people"
    if standing.most(what, people) is None:
        return
    used = guests if guest else people
    if invited:
        used += await tx.value(
            "SELECT count(*) FROM identity.invitation WHERE org_id = :org AND accepted_at IS NULL"
            " AND withdrawn_at IS NULL AND expires_at > now() AND (role = 'guest') = :guest",
            org=_org(tx), guest=guest,
        )  # fmt: skip
    standing.room(what, people, used)
