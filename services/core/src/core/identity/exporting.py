"""Emails about an export of everything."""

from uuid import UUID

from core.identity import mails
from core.identity.organizations import org_of
from core.kit.db import Tx


async def asked(tx: Tx, by: UUID) -> None:
    """The other owners hear of it, because it has all private projects too."""
    org = await tx.value("SELECT name FROM identity.organization WHERE id = :org", org=org_of(tx))
    who = await tx.value("SELECT name FROM identity.user_account WHERE id = :id", id=by)
    for r in await tx.all(
        "SELECT u.email FROM identity.membership m JOIN identity.user_account u"
        " ON u.id = m.user_id WHERE m.org_id = :org AND m.ended_at IS NULL AND m.role = 'owner'"
        " AND m.user_id <> :by",
        org=org_of(tx), by=by,
    ):  # fmt: skip
        await mails.queue(tx, "export_asked", r.email, org=org, org_id=str(org_of(tx)), by=who)


async def finished(tx: Tx, to: UUID, *, good: bool) -> None:
    row = await tx.one(
        "SELECT u.email, o.name FROM identity.membership m"
        " JOIN identity.user_account u ON u.id = m.user_id"
        " JOIN identity.organization o ON o.id = m.org_id"
        " WHERE m.org_id = :org AND m.user_id = :to AND m.ended_at IS NULL"
        " AND m.role IN ('owner', 'administrator')",
        org=org_of(tx), to=to,
    )  # fmt: skip
    if row:
        kind: mails.Kind = "export_ready" if good else "export_failed"
        await mails.queue(tx, kind, row.email, org=row.name, org_id=str(org_of(tx)))
