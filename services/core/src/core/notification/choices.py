"""How each person wants to hear of what: by kind, by project, and at which times."""

import json
from collections.abc import Collection, Mapping
from datetime import UTC, datetime, time
from typing import Literal, get_args
from uuid import UUID

from pydantic import BaseModel

from core.kit.db import Tx
from core.notification.timing import MORNING, Clock, email_at, next_time, push_at

Kind = Literal[
    "assigned", "mentioned", "commented", "approval", "client", "due", "status", "budget"
]
KINDS: tuple[Kind, ...] = get_args(Kind)


class Ways(BaseModel):
    """Where a kind of notice goes."""

    app: bool
    email: bool
    # To their phones
    push: bool


# With choices of their own, for one person
MOST_PROJECTS = 200

type Kinds = dict[Kind, Ways]

# Until someone chooses. By email only what is meant for them and may not wait
USUAL: Mapping[Kind, Ways] = {
    "assigned": Ways(app=True, email=True, push=True),
    "mentioned": Ways(app=True, email=True, push=True),
    "commented": Ways(app=True, email=False, push=False),
    "approval": Ways(app=True, email=True, push=True),
    # Between the team and its clients: whose turn it is, and what was decided
    "client": Ways(app=True, email=True, push=True),
    "due": Ways(app=True, email=True, push=True),
    "status": Ways(app=True, email=False, push=False),
    "budget": Ways(app=True, email=True, push=True),
}


# Clients are not here every day, so what is said to them goes out by email too
USUAL_FOR_CLIENTS: Mapping[Kind, Ways] = {
    **USUAL,
    "commented": Ways(app=True, email=True, push=True),
}


class Preferences(Clock):
    # Always there in an answer, so without the usual values
    zone: str
    quiet_from: time | None
    quiet_to: time | None
    digest_at: time | None
    kinds: Kinds
    # 0 until they are saved for the first time
    version: int


def org_of(tx: Tx) -> UUID:
    assert tx.org_id is not None  # noqa: S101
    return tx.org_id


def _kinds(saved: Mapping[str, object] | None, usual: Mapping[Kind, Ways] = USUAL) -> Kinds:
    """One that was added after they chose is as usual."""
    return dict(usual) | {k: _ways(v) for k, v in (saved or {}).items() if k in KINDS}


def _ways(saved: object) -> Ways:
    """Whoever chose before there were phones gets there what they get by email."""
    return Ways.model_validate({"push": saved["email"]} | saved if isinstance(saved, dict) else 0)


async def clocks(tx: Tx, people: Collection[UUID]) -> dict[UUID, Clock]:
    rows = await tx.all(
        "SELECT user_id, zone, quiet_from, quiet_to, digest_at FROM notification.person"
        " WHERE org_id = :org AND user_id = ANY(:people)",
        org=org_of(tx), people=list(people),
    )  # fmt: skip
    known = {r.user_id: Clock.model_validate(r, from_attributes=True) for r in rows}
    return {p: known.get(p, Clock()) for p in people}


async def ways(
    tx: Tx, people: Collection[UUID], project_id: UUID, kind: Kind, *, clients: bool = False
) -> dict[UUID, Ways]:
    """What they chose for the project, or else for all of them."""
    rows = await tx.all(
        "SELECT DISTINCT ON (user_id) user_id, kinds FROM notification.choice"
        " WHERE org_id = :org AND user_id = ANY(:people)"
        "   AND (project_id = :p OR project_id IS NULL)"
        " ORDER BY user_id, project_id NULLS LAST",
        org=org_of(tx), people=list(people), p=project_id,
    )  # fmt: skip
    chosen = {r.user_id: _kinds(r.kinds) for r in rows}
    usual = USUAL_FOR_CLIENTS if clients else USUAL
    return {p: chosen.get(p, usual)[kind] for p in people}


async def preferences(tx: Tx, user_id: UUID, *, client: bool = False) -> Preferences:
    usual = USUAL_FOR_CLIENTS if client else USUAL
    row = await tx.one(
        "SELECT zone, quiet_from, quiet_to, digest_at, version FROM notification.person"
        " WHERE org_id = :org AND user_id = :who",
        org=org_of(tx), who=user_id,
    )  # fmt: skip
    kinds = await tx.value(
        "SELECT kinds FROM notification.choice"
        " WHERE org_id = :org AND user_id = :who AND project_id IS NULL",
        org=org_of(tx), who=user_id,
    )  # fmt: skip
    if row is None:
        return Preferences(**Clock().model_dump(), kinds=_kinds(kinds, usual), version=0)
    return Preferences(
        zone=row.zone, quiet_from=row.quiet_from, quiet_to=row.quiet_to, digest_at=row.digest_at,
        kinds=_kinds(kinds, usual), version=row.version,
    )  # fmt: skip


async def know(tx: Tx, people: Collection[UUID]) -> None:
    """From now on these are reminded of what is due. Until they save anything, version 0."""
    if people:
        await tx.run(
            "INSERT INTO notification.person (org_id, user_id, zone, remind_at, version)"
            " SELECT :org, p, 'UTC', :remind, 0 FROM unnest(CAST(:people AS uuid[])) AS p"
            " ON CONFLICT DO NOTHING",
            org=org_of(tx), people=sorted(people),
            remind=next_time(datetime.now(UTC), MORNING, "UTC"),
        )  # fmt: skip


class Stale(Exception):
    """They changed them first in another window."""

    def __init__(self, current: Preferences) -> None:
        self.current = current


async def save(tx: Tx, user_id: UUID, version: int, clock: Clock, kinds: Kinds) -> Preferences:
    now = datetime.now(UTC)
    values = {
        "org": org_of(tx), "who": user_id, "version": version, "zone": clock.zone,
        "quiet_from": clock.quiet_from, "quiet_to": clock.quiet_to, "digest_at": clock.digest_at,
        "remind": next_time(now, MORNING, clock.zone),
    }  # fmt: skip
    saved = await tx.run(
        "INSERT INTO notification.person AS p"
        "   (org_id, user_id, zone, quiet_from, quiet_to, digest_at, remind_at)"
        " VALUES (:org, :who, :zone, CAST(:quiet_from AS time), CAST(:quiet_to AS time),"
        "   CAST(:digest_at AS time), :remind)"
        " ON CONFLICT (org_id, user_id) DO UPDATE SET zone = excluded.zone,"
        "   quiet_from = excluded.quiet_from, quiet_to = excluded.quiet_to,"
        "   digest_at = excluded.digest_at, version = p.version + 1,"
        # In another zone, the morning is at another moment
        "   remind_at = CASE WHEN p.zone = excluded.zone THEN p.remind_at"
        "     ELSE excluded.remind_at END"
        " WHERE p.version = :version",
        **values,
    )  # fmt: skip
    if not saved:
        raise Stale(await preferences(tx, user_id))
    await choose(tx, user_id, None, kinds)
    # What waits already goes out as they want it from now on
    for r in await tx.all(
        "SELECT id, first_at, email_at IS NOT NULL AS email, push_at IS NOT NULL AS push"
        " FROM notification.notice WHERE org_id = :org AND user_id = :who"
        "   AND (email_at IS NOT NULL OR push_at IS NOT NULL) FOR UPDATE",
        org=org_of(tx), who=user_id,
    ):  # fmt: skip
        await tx.run(
            "UPDATE notification.notice SET email_at = CAST(:email AS timestamptz),"
            "   push_at = CAST(:push AS timestamptz) WHERE org_id = :org AND id = :id",
            org=org_of(tx), id=r.id, email=email_at(r.first_at, clock) if r.email else None,
            push=push_at(r.first_at, clock) if r.push else None,
        )  # fmt: skip
    return await preferences(tx, user_id)


async def choose(tx: Tx, user_id: UUID, project_id: UUID | None, kinds: Kinds) -> None:
    await tx.run(
        "INSERT INTO notification.choice (org_id, user_id, project_id, kinds)"
        " VALUES (:org, :who, CAST(:p AS uuid), CAST(:kinds AS jsonb))"
        " ON CONFLICT (org_id, user_id, project_id) DO UPDATE SET kinds = excluded.kinds",
        org=org_of(tx), who=user_id, p=project_id,
        kinds=json.dumps({k: w.model_dump() for k, w in kinds.items()}),
    )  # fmt: skip


async def as_usual(tx: Tx, user_id: UUID, project_id: UUID) -> None:
    """Back to what they chose for all projects."""
    await tx.run(
        "DELETE FROM notification.choice"
        " WHERE org_id = :org AND user_id = :who AND project_id = :p",
        org=org_of(tx), who=user_id, p=project_id,
    )  # fmt: skip


async def of_projects(tx: Tx, user_id: UUID) -> dict[UUID, Kinds]:
    rows = await tx.all(
        "SELECT project_id, kinds FROM notification.choice"
        " WHERE org_id = :org AND user_id = :who AND project_id IS NOT NULL",
        org=org_of(tx), who=user_id,
    )  # fmt: skip
    return {r.project_id: _kinds(r.kinds) for r in rows}
