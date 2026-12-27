"""What every part of the file module shares."""

from contextlib import AbstractAsyncContextManager
from typing import Annotated, Literal
from uuid import UUID

from fastapi import Depends

from core.identity.public import OrgContext
from core.kit.api import Idempotency, if_match
from core.kit.db import Module, Tx
from core.kit.runtime import Runtime

# Long enough to begin a download, which then runs as long as it takes
OPEN_SECONDS = 120
PICTURE_SECONDS = 900
Repeatable = Annotated[Idempotency, Depends()]
Version = Annotated[int, Depends(if_match)]
# A receipt belongs to an expense, and only who sees that sees the receipt
Purpose = Literal["library", "receipt"]
State = Literal["scanning", "ready", "blocked"]
BlockedFor = Literal["virus", "program", "too_complex", "lost"]
Checked = Literal["whole", "parts", "locked"]
Preview = Literal["none", "waiting", "ready", "failed"]


def org_of(tx: Tx) -> UUID:
    assert tx.org_id is not None  # noqa: S101
    return tx.org_id


def shelf(run: Runtime, org: OrgContext) -> AbstractAsyncContextManager[Tx]:
    return run.db.transaction(Module.FILE, org_id=org.org_id, user_id=org.user_id)
