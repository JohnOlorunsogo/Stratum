"""Teams: people who can be put on a project as one."""

from collections.abc import Collection
from uuid import UUID, uuid7

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from core.identity.organizations import administer, org_of
from core.kit import audit, events
from core.kit.authz import Authz, Grant
from core.kit.db import Module, Tx
from core.kit.errors import Problem, not_found
from core.kit.events import Envelope, EventData, Reader

TEAM_CHANGED = events.define("identity.team.changed", "identity.events", EventData)
TEAM_ENDED = events.define("identity.team.ended", "identity.events", EventData)


class Team(BaseModel):
    id: UUID
    name: str
    lead_id: UUID | None
    member_ids: list[UUID]
    version: int


_TEAM = (
    "SELECT t.id, t.name, t.lead_id, t.version,"
    " ARRAY(SELECT m.user_id FROM identity.team_member m"
    "       WHERE m.org_id = t.org_id AND m.team_id = t.id ORDER BY m.user_id) AS member_ids"
    " FROM identity.team t WHERE t.org_id = :org"
)


async def every(tx: Tx) -> list[Team]:
    rows = await tx.all(f"{_TEAM} ORDER BY lower(t.name) LIMIT 1000", org=org_of(tx))
    return [Team.model_validate(r, from_attributes=True) for r in rows]


async def get(tx: Tx, team_id: UUID) -> Team:
    row = await tx.one(f"{_TEAM} AND t.id = :id", org=org_of(tx), id=team_id)
    if row is None:
        raise not_found()
    return Team.model_validate(row, from_attributes=True)


async def create(tx: Tx, authz: Authz, name: str, lead: UUID | None, people: set[UUID]) -> Team:
    await administer(tx)
    team_id = uuid7()
    await _save(
        tx, "INSERT INTO identity.team (org_id, id, name, lead_id)"
        " VALUES (:org, :id, :name, :lead)",
        id=team_id, name=name, lead=lead,
    )  # fmt: skip
    await _put(tx, team_id, people, set())
    await _check(tx, lead, people)
    await _told(tx, authz, team_id, 1, "team.created", people, set())
    return await get(tx, team_id)


async def change(
    tx: Tx, authz: Authz, team_id: UUID, version: int,
    name: str, lead: UUID | None, people: set[UUID],
) -> Team | None:  # fmt: skip
    """None when someone else changed it first."""
    await administer(tx)
    now = await get(tx, team_id)
    if now.version != version:
        return None
    before = set(now.member_ids)
    if (now.name, now.lead_id, before) == (name, lead, people):
        return now
    await _check(tx, lead, people)
    await _save(
        tx, "UPDATE identity.team SET name = :name, lead_id = :lead, version = version + 1"
        " WHERE org_id = :org AND id = :id",
        id=team_id, name=name, lead=lead,
    )  # fmt: skip
    await _put(tx, team_id, people - before, before - people)
    await _told(
        tx, authz, team_id, version + 1, "team.changed", people - before, before - people
    )  # fmt: skip
    return await get(tx, team_id)


async def remove(tx: Tx, authz: Authz, team_id: UUID) -> None:
    await administer(tx)
    now = await get(tx, team_id)
    await tx.run(
        "DELETE FROM identity.team WHERE org_id = :org AND id = :id", org=org_of(tx), id=team_id
    )
    await events.emit(
        tx, TEAM_ENDED, subject=team_id, key=org_of(tx), data=EventData(version=now.version + 1)
    )
    await audit.record(tx, "team.removed", target=team_id, kind="team")
    _write_after_commit(tx, authz, team_id)


async def leave_all(tx: Tx, authz: Authz, user_id: UUID) -> None:
    """Someone left the organization. Coming back later must not bring their teams back."""
    for row in await tx.all(
        "WITH gone AS (DELETE FROM identity.team_member WHERE org_id = :org AND user_id = :user"
        " RETURNING team_id) UPDATE identity.team SET version = version + 1,"
        " lead_id = nullif(lead_id, :user)"
        " WHERE org_id = :org AND id IN (SELECT team_id FROM gone) RETURNING id, version",
        org=org_of(tx), user=user_id,
    ):  # fmt: skip
        await _told(tx, authz, row.id, row.version, "team.changed", set(), {user_id})


async def _save(tx: Tx, sql: str, **values: object) -> None:
    try:
        await tx.run(sql, org=org_of(tx), **values)
    except IntegrityError as e:
        if "team_name" in str(e.orig):
            raise Problem(409, "name_taken", "Another team has this name") from e
        raise


async def _check(tx: Tx, lead: UUID | None, people: set[UUID]) -> None:
    if lead is not None and lead not in people:
        raise Problem(422, "lead_not_in_team", "The team lead must be in the team")
    known = await tx.value(
        "SELECT count(*) FROM identity.membership WHERE org_id = :org AND user_id = ANY(:people)"
        " AND ended_at IS NULL AND role <> 'guest'",
        org=org_of(tx), people=list(people),
    )  # fmt: skip
    if known != len(people):
        raise Problem(422, "not_a_member", "Only members of the organization can be in a team")


async def _put(tx: Tx, team_id: UUID, add: set[UUID], drop: set[UUID]) -> None:
    if add:
        await _check(tx, None, add)
        await tx.conn.execute(
            text(
                "INSERT INTO identity.team_member (org_id, team_id, user_id)"
                " VALUES (:org, :team, :user)"
            ),
            [{"org": org_of(tx), "team": team_id, "user": u} for u in sorted(add)],
        )
    await tx.run(
        "DELETE FROM identity.team_member"
        " WHERE org_id = :org AND team_id = :team AND user_id = ANY(:drop)",
        org=org_of(tx), team=team_id, drop=list(drop),
    )  # fmt: skip


async def _told(
    tx: Tx, authz: Authz, team_id: UUID, version: int,
    action: audit.Action, added: set[UUID], removed: set[UUID],
) -> None:  # fmt: skip
    await events.emit(
        tx, TEAM_CHANGED, subject=team_id, key=org_of(tx), data=EventData(version=version)
    )
    await audit.record(
        tx, action, target=team_id, kind="team",
        added=",".join(map(str, sorted(added))) or None,
        removed=",".join(map(str, sorted(removed))) or None,
    )  # fmt: skip
    _write_after_commit(tx, authz, team_id)


# --- for other modules ------------------------------------------------------


async def of_person(tx: Tx, user_id: UUID) -> list[UUID]:
    rows = await tx.all(
        "SELECT team_id FROM identity.team_member WHERE org_id = :org AND user_id = :user",
        org=org_of(tx), user=user_id,
    )  # fmt: skip
    return [r.team_id for r in rows]


async def people_of(tx: Tx, team_ids: Collection[UUID]) -> dict[UUID, set[UUID]]:
    found: dict[UUID, set[UUID]] = {t: set() for t in team_ids}
    for r in await tx.all(
        "SELECT team_id, user_id FROM identity.team_member"
        " WHERE org_id = :org AND team_id = ANY(:teams)",
        org=org_of(tx), teams=list(team_ids),
    ):  # fmt: skip
        found[r.team_id].add(r.user_id)
    return found


# --- grants in the permission engine ----------------------------------------


def _write_after_commit(tx: Tx, authz: Authz, team_id: UUID) -> None:
    db, org_id = tx.db, org_of(tx)

    async def write() -> None:
        async with db.transaction(Module.IDENTITY, org_id=org_id) as after:
            await write_grants(after, authz, team_id)

    tx.after_commit(write)


async def write_grants(tx: Tx, authz: Authz, team_id: UUID) -> None:
    """The team stays locked while the engine is told, so an older state never arrives last."""
    await tx.run(
        "SELECT FROM identity.team WHERE org_id = :org AND id = :id FOR UPDATE",
        org=org_of(tx), id=team_id,
    )  # fmt: skip
    people = (await people_of(tx, [team_id]))[team_id]
    obj = f"team:{team_id}"
    await authz.replace_grants(obj, [Grant(f"user:{u}", "member", obj) for u in people])


class TeamGrants(Reader):
    """Keeps the permission engine equal to who is in each team."""

    name = "identity.team_grants"
    topics = ("identity.events",)
    module = Module.IDENTITY
    authz: Authz

    async def handle(self, tx: Tx, event: Envelope) -> None:
        if event.type in (TEAM_CHANGED.name, TEAM_ENDED.name):
            await write_grants(tx, self.authz, UUID(event.subject))
