"""What every part of the work module shares."""

from contextlib import AbstractAsyncContextManager
from datetime import date
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import Depends
from pydantic import AfterValidator, BaseModel

from core.identity.public import InOrg, OrgContext
from core.kit.api import Idempotency, if_match
from core.kit.db import Module, Tx
from core.kit.errors import Problem, not_found
from core.kit.limits import HEAVY
from core.kit.runtime import Run, Runtime

Repeatable = Annotated[Idempotency, Depends()]
Version = Annotated[int, Depends(if_match)]


async def _heavy(org: InOrg, run: Run) -> None:
    await run.limits.hit(HEAVY, str(org.user_id))


# For endpoints where one request does the work of hundreds
MANY_AT_ONCE = [Depends(_heavy)]


def _sensible(day: date) -> date:
    if not 1970 <= day.year <= 2100:
        raise ValueError("must be a year between 1970 and 2100")
    return day


# When something is planned. One mistyped year would stretch the plan of a whole project
Day = Annotated[date, AfterValidator(_sensible)]


def org_of(tx: Tx) -> UUID:
    assert tx.org_id is not None  # noqa: S101
    return tx.org_id


def work(run: Runtime, org: OrgContext) -> AbstractAsyncContextManager[Tx]:
    return run.db.transaction(Module.WORK, org_id=org.org_id, user_id=org.user_id)


def archived() -> Problem:
    return Problem(409, "project_archived", "This project is archived, so it cannot be changed")


async def hold(
    tx: Tx, project_id: UUID,
    lock: Literal["KEY SHARE", "NO KEY UPDATE", "UPDATE"] = "NO KEY UPDATE",
    *, archived_too: bool = False,
) -> None:  # fmt: skip
    """Call before any change inside a project: it refuses a deleted or archived one, and keeps it
    from becoming either until the change is saved.

    KEY SHARE lets other changes go on. NO KEY UPDATE makes them wait for each other. UPDATE waits
    for them all."""
    row = await tx.one(
        "SELECT archived_at FROM work.project"  # noqa: S608
        f" WHERE org_id = :org AND id = :p AND deleted_at IS NULL FOR {lock}",
        org=org_of(tx), p=project_id,
    )  # fmt: skip
    if row is None:
        raise not_found()
    if row.archived_at and not archived_too:
        raise archived()


class Stale(Exception):
    """Someone else changed the record first."""

    def __init__(self, current: BaseModel, version: int) -> None:
        self.current, self.version = current, version


def columns(model: type[BaseModel], *leave_out: str) -> str:
    return ", ".join(f for f in model.model_fields if f not in leave_out)


def read[T: BaseModel](kind: type[T], row: Any) -> T:
    return kind.model_validate(row, from_attributes=True)
