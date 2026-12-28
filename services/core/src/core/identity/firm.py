"""Who there is, how they sign in and who waits at the door, for the dashboards of owners and
administrators."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel

from core.identity.organizations import org_of
from core.kit.db import Tx


class FirmTeam(BaseModel):
    id: UUID
    name: str
    people: set[UUID]


class FirmPeople(BaseModel):
    """Everyone but guests."""

    # Since when each is here
    joined: dict[UUID, datetime]
    teams: list[FirmTeam]
    administrators: int


class WaysIn(BaseModel):
    """How many people get in with what is best of theirs."""

    passkey: int
    # A password and a code from an app
    app: int
    # Only through the organization's own system, which asks what it wants
    single_sign_on: int
    # A password alone
    weak: int
    required: bool


class ToDo(BaseModel):
    """Something an administrator should see to."""

    kind: Literal["join_requests", "invitations", "locked", "weak", "api_keys", "no_lead"]
    count: int
    # The oldest that waits, or the first that ends
    at: datetime | None = None


async def people(tx: Tx) -> FirmPeople:
    org = org_of(tx)
    members = await tx.all(
        "SELECT user_id, role, created_at FROM identity.membership"
        " WHERE org_id = :org AND ended_at IS NULL AND role <> 'guest'",
        org=org,
    )
    joined = {r.user_id: r.created_at for r in members}
    rows = await tx.all(
        "SELECT t.id, t.name, coalesce(array_agg(m.user_id) FILTER (WHERE m.user_id IS NOT NULL),"
        "   '{}') AS people FROM identity.team t"
        " LEFT JOIN identity.team_member m ON m.org_id = t.org_id AND m.team_id = t.id"
        " WHERE t.org_id = :org GROUP BY t.org_id, t.id, t.name ORDER BY lower(t.name)",
        org=org,
    )
    return FirmPeople(
        joined=joined,
        teams=[FirmTeam(id=r.id, name=r.name, people=set(r.people) & joined.keys()) for r in rows],
        administrators=sum(r.role == "administrator" for r in members),
    )


async def sign_in(tx: Tx) -> WaysIn:
    row = await tx.one(
        "WITH p AS (SELECT m.role IN ('administrator', 'member') AND o.sso_since IS NOT NULL"
        "     AS through, o.require_second_factor, EXISTS (SELECT FROM identity.credential c"
        "       WHERE c.user_id = m.user_id AND c.kind = 'passkey') AS passkey,"
        "     EXISTS (SELECT FROM identity.credential c"
        "       WHERE c.user_id = m.user_id AND c.kind = 'totp') AS app"
        "   FROM identity.membership m JOIN identity.organization o ON o.id = m.org_id"
        "   WHERE m.org_id = :org AND m.ended_at IS NULL AND m.role <> 'guest')"
        " SELECT count(*) FILTER (WHERE passkey) AS passkey,"
        "   count(*) FILTER (WHERE app AND NOT passkey) AS app,"
        "   count(*) FILTER (WHERE through AND NOT app AND NOT passkey) AS single_sign_on,"
        "   count(*) FILTER (WHERE NOT through AND NOT app AND NOT passkey) AS weak,"
        "   coalesce(bool_or(require_second_factor), false) AS required FROM p",
        org=org_of(tx),
    )
    return WaysIn.model_validate(row, from_attributes=True)


async def to_do(tx: Tx) -> list[ToDo]:
    """What waits here, the people who cannot get in before all else."""
    rows = await tx.all(
        "SELECT 'join_requests' AS kind, count(*) AS n, min(created_at) AS at"
        "   FROM identity.join_request WHERE org_id = :org AND decided_at IS NULL"
        " UNION ALL SELECT 'locked', count(*), min(locked_at) FROM identity.membership"
        "   WHERE org_id = :org AND ended_at IS NULL AND locked_at IS NOT NULL"
        " UNION ALL SELECT 'invitations', count(*), min(expires_at) FROM identity.invitation"
        "   WHERE org_id = :org AND accepted_at IS NULL AND withdrawn_at IS NULL"
        "     AND expires_at < now() + interval '3 days'"
        " UNION ALL SELECT 'api_keys', count(*), min(expires_at) FROM identity.api_key"
        "   WHERE org_id = :org AND ended_at IS NULL"
        "     AND expires_at BETWEEN now() AND now() + interval '14 days'",
        org=org_of(tx),
    )
    return [ToDo(kind=r.kind, count=r.n, at=r.at) for r in rows if r.n]
