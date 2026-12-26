"""What every part of the work module shares."""

from contextlib import AbstractAsyncContextManager
from typing import Annotated, Any
from uuid import UUID

from fastapi import Depends
from pydantic import BaseModel

from core.identity.public import OrgContext
from core.kit.api import Idempotency, if_match
from core.kit.db import Module, Tx
from core.kit.runtime import Runtime

Repeatable = Annotated[Idempotency, Depends()]
Version = Annotated[int, Depends(if_match)]


def org_of(tx: Tx) -> UUID:
    assert tx.org_id is not None  # noqa: S101
    return tx.org_id


def work(run: Runtime, org: OrgContext) -> AbstractAsyncContextManager[Tx]:
    return run.db.transaction(Module.WORK, org_id=org.org_id, user_id=org.user_id)


class Stale(Exception):
    """Someone else changed the record first."""

    def __init__(self, current: BaseModel, version: int) -> None:
        self.current, self.version = current, version


def columns(model: type[BaseModel], *leave_out: str) -> str:
    return ", ".join(f for f in model.model_fields if f not in leave_out)


def read[T: BaseModel](kind: type[T], row: Any) -> T:
    return kind.model_validate(row, from_attributes=True)
