"""Things that take several steps, such as a password followed by a code.

Whoever holds the signed handle may continue. A handle for one kind of flow does not open another.
"""

import json
from dataclasses import dataclass
from datetime import timedelta
from typing import Any, Literal
from uuid import UUID, uuid7

from core.kit.db import Tx
from core.kit.errors import Problem
from core.kit.keys import keys

Kind = Literal["enrol", "recover", "second_factor", "passkey_new", "passkey_use", "totp",
               "provider", "phone", "sso"]  # fmt: skip
MOMENT = timedelta(minutes=10)
HOUR = timedelta(hours=1)
LONG = timedelta(hours=24)
MAX_FAILURES = 5


@dataclass
class Flow:
    id: UUID
    kind: Kind
    user_id: UUID | None
    data: dict[str, Any]


def expired() -> Problem:
    return Problem(410, "expired", "This link or step has expired, or was already used")


async def begin(
    tx: Tx, kind: Kind, *, user_id: UUID | None = None, lasts: timedelta = MOMENT, **data: Any
) -> Flow:
    flow = Flow(uuid7(), kind, user_id, data)
    await tx.run(
        "INSERT INTO identity.flow (id, kind, user_id, data, expires_at)"
        " VALUES (:id, :kind, :user, CAST(:data AS jsonb), now() + :lasts)",
        id=flow.id, kind=kind, user=user_id, data=json.dumps(data), lasts=lasts,
    )  # fmt: skip
    return flow


def handle(flow: Flow) -> str:
    return keys().link(f"flow/{flow.kind}", flow.id)


async def resume(tx: Tx, kind: Kind, token: str) -> Flow:
    """Locks the flow, so two requests cannot both finish it."""
    ids = keys().read_link(f"flow/{kind}", token)
    row = ids and await tx.one(
        "SELECT id, user_id, data FROM identity.flow WHERE id = :id AND kind = :kind"
        " AND used_at IS NULL AND expires_at > now() AND failures < :most FOR UPDATE",
        id=ids[0], kind=kind, most=MAX_FAILURES,
    )  # fmt: skip
    if not row:
        raise expired()
    return Flow(row.id, kind, row.user_id, row.data)


async def keep(tx: Tx, flow: Flow) -> None:
    await tx.run(
        "UPDATE identity.flow SET data = CAST(:data AS jsonb) WHERE id = :id",
        id=flow.id, data=json.dumps(flow.data),
    )  # fmt: skip


async def fail(tx: Tx, flow: Flow) -> None:
    await tx.run("UPDATE identity.flow SET failures = failures + 1 WHERE id = :id", id=flow.id)


async def finish(tx: Tx, flow: Flow) -> None:
    await tx.run("UPDATE identity.flow SET used_at = now() WHERE id = :id", id=flow.id)


async def cancel_all(tx: Tx, user_id: UUID) -> None:
    """Steps begun under the old ways to sign in must not finish after those have changed.

    Call before changing them. The lock waits for whoever is storing a step right now, so that
    step is seen and cancelled too."""
    await tx.run("SELECT FROM identity.user_account WHERE id = :user FOR UPDATE", user=user_id)
    await tx.run(
        "UPDATE identity.flow SET used_at = now() WHERE user_id = :user AND used_at IS NULL",
        user=user_id,
    )


async def cancel(tx: Tx, kind: Kind, user_id: UUID, *, org: UUID | None = None) -> None:
    """A newer flow of the same kind replaces the ones before it."""
    await tx.run(
        "UPDATE identity.flow SET used_at = now()"
        " WHERE user_id = :user AND kind = :kind AND used_at IS NULL"
        " AND (CAST(:org AS text) IS NULL OR data->>'org' = :org)",
        user=user_id, kind=kind, org=str(org) if org else None,
    )  # fmt: skip
