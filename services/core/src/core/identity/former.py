"""Deleting a person's account (CMP-2). Who they were goes. What they did in an organization is that
organization's, and stays there under "Former member"."""

from collections.abc import Sequence
from typing import Any
from uuid import UUID

from core.identity import accounts, closing, mails, pictures, sessions
from core.identity.accounts import email_of
from core.identity.organizations import (
    count_other_owners,
    one_change_at_a_time,
    org_of,
    remove_member,
)
from core.kit import audit, events
from core.kit.authz import Authz
from core.kit.db import Tx
from core.kit.errors import Problem, not_found
from core.kit.events import EventData

FORMER = "Former member"
# For each organization they were ever in, so that all forget what is only theirs
ACCOUNT_DELETED = events.define("identity.account.deleted", "identity.events", EventData)


async def _where(tx: Tx, who: UUID) -> Sequence[Any]:
    """Every organization that knows them, always in the same order, so that two such changes
    cannot wait for each other."""
    return await tx.all(
        "SELECT org_id, bool_or(here) AS here FROM ("
        "  SELECT org_id, ended_at IS NULL AS here FROM identity.membership WHERE user_id = :who"
        "  UNION ALL SELECT org_id, false FROM identity.join_request WHERE user_id = :who"
        "  UNION ALL SELECT org_id, false FROM identity.invitation WHERE email ="
        "    (SELECT email FROM identity.user_account WHERE id = :who)"
        ") x GROUP BY org_id ORDER BY org_id",
        who=who,
    )


async def _need_them(tx: Tx, who: UUID, places: Sequence[Any]) -> list[dict[str, str]]:
    """Organizations that would be left without an owner. Locks each."""
    found = []
    for place in places:
        async with tx.within(place.org_id):
            await one_change_at_a_time(tx)
            org = await tx.one(
                "SELECT o.id, o.name, o.status, m.role FROM identity.organization o"
                " JOIN identity.membership m ON m.org_id = o.id AND m.user_id = :who"
                "  AND m.ended_at IS NULL WHERE o.id = :org",
                org=place.org_id, who=who,
            )  # fmt: skip
            if (
                org
                and org.role == "owner"
                and org.status in ("active", "suspended")
                and not await count_other_owners(tx, who)
            ):
                found.append({"id": str(org.id), "name": org.name})
    return found


async def delete_account(tx: Tx, authz: Authz) -> None:
    """Of the person this transaction acts for. Cannot be undone."""
    who = tx.user_id
    if who is None or not await tx.value(
        "SELECT 1 FROM identity.user_account WHERE id = :who AND deleted_at IS NULL FOR UPDATE",
        who=who,
    ):
        raise not_found()
    email = await email_of(tx, who)
    places = await _where(tx, who)
    if needed := await _need_them(tx, who, places):
        raise Problem(
            409, "last_owner", "You are the only owner of " + ", ".join(o["name"] for o in needed)
            + ". Make someone else an owner, or close it first", organizations=needed,
        )  # fmt: skip
    for place in places:
        async with tx.within(place.org_id):
            if place.here:
                # One that never opened has nobody left who could want it
                await closing.give_up(tx, place.org_id, who)
                await remove_member(tx, authz, who, how="account deleted")
            await _leave_no_trace(tx, who, email)
            await events.emit(
                tx, ACCOUNT_DELETED, subject=who, key=org_of(tx), data=EventData(version=1)
            )
    await sessions.end_all(tx, who, "changed")
    await accounts.forget_methods(tx, who)
    await pictures.remove(tx, who)
    # Their addresses on phones go with the sessions
    await tx.run("DELETE FROM identity.session WHERE user_id = :who", who=who)
    await tx.run("DELETE FROM identity.mail WHERE recipient = :email", email=email)
    await tx.run(
        "UPDATE identity.user_account SET email = :gone, name = :former, locale = 'en',"
        " time_zone = 'UTC', deleted_at = now(), version = version + 1 WHERE id = :who",
        gone=f"deleted-{who}", former=FORMER, who=who,
    )  # fmt: skip
    await mails.queue(tx, "account_deleted", email)


async def _leave_no_trace(tx: Tx, who: UUID, email: str) -> None:
    for row in await tx.all(
        "UPDATE identity.invitation SET withdrawn_at = now() WHERE org_id = :org AND email = :email"
        " AND accepted_at IS NULL AND withdrawn_at IS NULL RETURNING id",
        org=org_of(tx), email=email,
    ):  # fmt: skip
        await audit.record(tx, "invitation.withdrawn", target=row.id, kind="invitation")
    await tx.run(
        "UPDATE identity.invitation SET email = :gone WHERE org_id = :org AND email = :email",
        org=org_of(tx), gone=f"deleted-{who}", email=email,
    )  # fmt: skip
    await tx.run(
        "UPDATE identity.sso SET tested_as = NULL"
        " WHERE org_id = :org AND lower(tested_as) = :email",
        org=org_of(tx), email=email.lower(),
    )  # fmt: skip
    for table in ("join_request", "sso_person"):
        await tx.run(
            f"DELETE FROM identity.{table} WHERE org_id = :org AND user_id = :who",  # noqa: S608
            org=org_of(tx), who=who,
        )  # fmt: skip
