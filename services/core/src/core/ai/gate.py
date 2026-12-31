"""Whether AI may do anything in an organization.

Four things have to agree: operators have not stopped it, the organization switched it on, its plan
includes it, and it is neither suspended nor closing. All are read from the database each time and
never kept, so off means off at once.
"""

from typing import Annotated
from uuid import UUID

from fastapi import Depends

from core.identity.public import InOrg, OrgContext, Session, is_running, standing_of
from core.kit.db import Module, Tx
from core.kit.errors import Problem
from core.kit.runtime import Run, Runtime

# When in doubt it is stopped: a row that is missing lets nobody in
OPEN = "EXISTS (SELECT FROM ai.stop WHERE NOT stopped OR :org = ANY(let_in))"


async def open_here(tx: Tx) -> bool:
    """Whether operators let this organization have AI at all."""
    return bool(await tx.value(f"SELECT {OPEN}", org=tx.org_id))


async def is_open(run: Runtime, org_id: UUID) -> bool:
    async with run.db.transaction(Module.AI, org_id=org_id) as tx:
        return await open_here(tx)


async def is_on(run: Runtime, org_id: UUID) -> bool:
    """Ask before anything that AI does, and again before each call to a model."""
    async with run.db.transaction(Module.AI, org_id=org_id) as tx:
        on = await tx.value(
            f"SELECT {OPEN}"  # noqa: S608
            " AND EXISTS (SELECT FROM ai.setting WHERE org_id = :org AND is_on)",
            org=org_id,
        )
    # Shut, nobody in it could switch it off any more
    if not on or not await is_running(run, org_id):
        return False
    standing = await standing_of(run, org_id)
    return standing.has("ai") and not standing.over


async def ensure_on(_: Session, org: InOrg, run: Run) -> OrgContext:
    """`Session` stands first: AI is for people, and a program with a key learns nothing here."""
    if not await is_on(run, org.org_id):
        raise Problem(409, "ai_off", "AI is off in this organization")
    return org


# What every endpoint of AI takes in place of `InOrg`. The few that must work while it is off are
# named in tests/test_ai.py, which fails for any other
WithAi = Annotated[OrgContext, Depends(ensure_on)]
