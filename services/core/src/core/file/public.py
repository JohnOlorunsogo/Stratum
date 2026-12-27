"""What other parts may use from the file module."""

from collections.abc import Collection
from uuid import UUID

from pydantic import BaseModel

from core.file import files
from core.file.base import State
from core.file.happenings import FILE_MOVED
from core.kit.db import Module
from core.kit.runtime import Runtime

__all__ = [
    "FILE_MOVED",
    "FileFacts",
    "ReceiptFacts",
    "drop_receipt",
    "drop_receipts",
    "file_facts",
    "receipts",
]


class FileFacts(BaseModel):
    id: UUID
    project_id: UUID
    name: str
    uploaded_by: UUID


class ReceiptFacts(FileFacts):
    # Of the newest version, and the number of the one that can be opened
    state: State
    number: int | None


async def file_facts(run: Runtime, org_id: UUID, ids: Collection[UUID]) -> dict[UUID, FileFacts]:
    """Those of these files that are in a library. Show them only to who may see their project."""
    if not ids:
        return {}
    async with run.db.transaction(Module.FILE, org_id=org_id) as tx:
        found = await files.some(tx, ids)
    return {
        f.id: FileFacts(id=f.id, project_id=f.project_id, name=f.name, uploaded_by=f.created_by)
        for f in found
        if f.purpose == "library"
    }


async def receipts(run: Runtime, org_id: UUID, ids: Collection[UUID]) -> dict[UUID, ReceiptFacts]:
    """Show them only to who may see the expense."""
    if not ids:
        return {}
    async with run.db.transaction(Module.FILE, org_id=org_id) as tx:
        found = await files.some(tx, ids)
    return {
        f.id: ReceiptFacts(
            id=f.id, project_id=f.project_id, name=f.name, uploaded_by=f.created_by,
            state=f.latest.state, number=f.current,
        )
        for f in found
        if f.purpose == "receipt"
    }  # fmt: skip


async def drop_receipt(run: Runtime, org_id: UUID, user_id: UUID, file_id: UUID) -> None:
    """Its expense is gone, or has another one now."""
    async with run.db.transaction(Module.FILE, org_id=org_id, user_id=user_id) as tx:
        found = await files.get(tx, file_id)
        if found and found.purpose == "receipt":
            await files.delete(tx, file_id, any_file=True)


async def drop_receipts(
    run: Runtime, org_id: UUID, project_id: UUID, *, keep: Collection[UUID]
) -> None:
    """Their project is gone for good."""
    async with run.db.transaction(Module.FILE, org_id=org_id) as tx:
        await files.purge(tx, project_id, "receipt", keep=keep)
