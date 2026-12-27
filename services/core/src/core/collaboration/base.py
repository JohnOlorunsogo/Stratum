"""What every part of the collaboration module shares."""

from contextlib import AbstractAsyncContextManager
from typing import Annotated, Literal
from uuid import UUID

from fastapi import Depends

from core.identity.public import OrgContext
from core.kit.api import Idempotency, if_match
from core.kit.db import Module, Tx
from core.kit.runtime import Runtime

Repeatable = Annotated[Idempotency, Depends()]
Version = Annotated[int, Depends(if_match)]
# What can be spoken about. A milestone is a task
About = Literal["project", "task", "file"]
# What a client can be asked to approve
Matter = Literal["task", "file"]
Audience = Literal["internal", "client"]


def org_of(tx: Tx) -> UUID:
    assert tx.org_id is not None  # noqa: S101
    return tx.org_id


def talk(run: Runtime, org: OrgContext) -> AbstractAsyncContextManager[Tx]:
    return run.db.transaction(Module.COLLABORATION, org_id=org.org_id, user_id=org.user_id)
