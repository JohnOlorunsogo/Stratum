"""What every part of the time and budget module shares."""

from contextlib import AbstractAsyncContextManager
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Any
from uuid import UUID

from fastapi import Depends
from pydantic import AfterValidator, BaseModel, StringConstraints

from core.identity.public import OrgContext
from core.kit.api import Idempotency, if_match
from core.kit.db import Module, Tx
from core.kit.errors import Problem, not_found
from core.kit.runtime import Runtime
from core.work.public import ProjectFacts, project_facts

Repeatable = Annotated[Idempotency, Depends()]
Version = Annotated[int, Depends(if_match)]
Note = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]

EARLIEST = date(2000, 1, 1)


def _worked(day: date) -> date:
    # It may already be tomorrow where the person is
    if not EARLIEST <= day <= datetime.now(UTC).date() + timedelta(days=1):
        raise ValueError("must be a day that has begun")
    return day


def _monday(day: date) -> date:
    if day.weekday() or not EARLIEST <= day <= datetime.now(UTC).date() + timedelta(days=366):
        raise ValueError("must be a Monday")
    return day


Worked = Annotated[date, AfterValidator(_worked)]
Monday = Annotated[date, AfterValidator(_monday)]


def org_of(tx: Tx) -> UUID:
    assert tx.org_id is not None  # noqa: S101
    return tx.org_id


def books(run: Runtime, org: OrgContext) -> AbstractAsyncContextManager[Tx]:
    return run.db.transaction(Module.TIME_BUDGET, org_id=org.org_id, user_id=org.user_id)


class Stale(Exception):
    """Someone else changed the record first."""

    def __init__(self, current: BaseModel, version: int) -> None:
        self.current, self.version = current, version


def read[T: BaseModel](kind: type[T], row: Any) -> T:
    return kind.model_validate(row, from_attributes=True)


async def require(run: Runtime, org: OrgContext, action: str, project_id: UUID) -> None:
    await run.authz.require_change(
        org.user_id, action, f"project:{project_id}", visible="can_view_internal"
    )


async def a_project(run: Runtime, org_id: UUID, project_id: UUID) -> ProjectFacts:
    found = (await project_facts(run, org_id, [project_id])).get(project_id)
    if found is None:
        raise not_found()
    return found


def _archived() -> Problem:
    return Problem(409, "project_archived", "This project is archived, so it cannot be changed")


async def not_archived(run: Runtime, org_id: UUID, project_id: UUID) -> None:
    """For taking something away, which a deleted project does not stop."""
    found = (await project_facts(run, org_id, [project_id])).get(project_id)
    if found and found.archived:
        raise _archived()


async def open_project(run: Runtime, org_id: UUID, project_id: UUID) -> ProjectFacts:
    """Refuses a project that is deleted or archived."""
    found = await a_project(run, org_id, project_id)
    if found.archived:
        raise _archived()
    return found
