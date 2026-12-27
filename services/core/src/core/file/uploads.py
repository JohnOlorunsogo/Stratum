"""Uploads in parts, straight from a browser to the storage.

Each part arrives whole or not at all. After a lost connection, or on another day, the same upload
goes on with the parts that are missing."""

import math
from collections.abc import Sequence
from datetime import datetime, timedelta
from uuid import UUID

from pydantic import BaseModel

from core.file import files
from core.file.base import Purpose, org_of
from core.file.files import File, doom, key_of
from core.kit.db import Tx
from core.kit.errors import Problem, not_found
from core.kit.storage import Part, Storage

MOST = 5 * 2**30
# The storage takes parts of 5 MB and up, and at most 10,000 of them
PART = 16 * 2**20
KEPT = timedelta(days=7)
LINK_SECONDS = 3600
# How many parts one answer gives links for
AHEAD = 24
MOST_OPEN = 100


class Upload(BaseModel):
    id: UUID
    project_id: UUID
    task_id: UUID | None
    purpose: Purpose
    file_id: UUID | None
    name: str
    size: int
    part_size: int
    handle: str
    created_by: UUID
    expires_at: datetime
    became: UUID | None

    @property
    def count(self) -> int:
        return math.ceil(self.size / self.part_size)

    def size_of(self, number: int) -> int:
        return min(self.part_size, self.size - (number - 1) * self.part_size)

    def whole(self, parts: Sequence[Part]) -> list[Part]:
        """Those that are as long as they should be."""
        return [p for p in parts if 0 < p.number <= self.count and p.size == self.size_of(p.number)]


async def start(
    tx: Tx, *, upload_id: UUID, handle: str, project_id: UUID, task_id: UUID | None,
    purpose: Purpose, file_id: UUID | None, name: str, size: int,
) -> Upload:  # fmt: skip
    row = await tx.one(
        "INSERT INTO file.upload (org_id, id, project_id, task_id, purpose, file_id, name, size,"
        "   part_size, handle, created_by, expires_at)"
        " VALUES (:org, :id, :p, :task, :purpose, :file, :name, :size, :part, :handle, :me,"
        "   now() + :kept) RETURNING *",
        org=org_of(tx), id=upload_id, p=project_id, task=task_id, purpose=purpose, file=file_id,
        name=name, size=size, part=PART, handle=handle, me=tx.user_id, kept=KEPT,
    )  # fmt: skip
    return Upload.model_validate(row, from_attributes=True)


async def stored(tx: Tx) -> int:
    """In bytes, with every version and what is on its way."""
    found: int = await tx.value(
        "SELECT (SELECT coalesce(sum(size), 0) FROM file.version WHERE org_id = :org)"
        " + (SELECT coalesce(sum(size), 0) FROM file.upload WHERE org_id = :org"
        "      AND became IS NULL AND expires_at > now())",
        org=org_of(tx),
    )  # fmt: skip
    return int(found)


async def one_at_a_time(tx: Tx) -> None:
    """Two uploads must not both take the last of the room."""
    await tx.run("SELECT pg_advisory_xact_lock(hashtextextended('storage:' || :o, 0))",
                 o=str(org_of(tx)))  # fmt: skip


async def open_count(tx: Tx) -> int:
    found: int = await tx.value(
        "SELECT count(*) FROM file.upload WHERE org_id = :org AND created_by = :me"
        " AND became IS NULL AND expires_at > now()",
        org=org_of(tx), me=tx.user_id,
    )  # fmt: skip
    return found


async def mine(tx: Tx, upload_id: UUID, *, lock: bool = False) -> Upload:
    row = await tx.one(
        "SELECT * FROM file.upload WHERE org_id = :org AND id = :id AND created_by = :me"  # noqa: S608
        " AND expires_at > now()" + (" FOR UPDATE" if lock else ""),
        org=org_of(tx), id=upload_id, me=tx.user_id,
    )  # fmt: skip
    if row is None:
        raise not_found()
    return Upload.model_validate(row, from_attributes=True)


async def join(storage: Storage, org_id: UUID, upload: Upload) -> None:
    """Puts the parts together. Fine if that was done, and only the answer got lost."""
    key = key_of(org_id, upload.id)
    if await storage.size(key) == upload.size:
        return
    parts = upload.whole(await storage.parts(key, upload.handle))
    if len(parts) != upload.count:
        raise Problem(
            409, "parts_missing", "Some of the file has not arrived yet",
            missing=sorted(set(range(1, upload.count + 1)) - {p.number for p in parts})[:AHEAD],
        )  # fmt: skip
    await storage.finish(key, upload.handle, parts)


async def complete(tx: Tx, upload_id: UUID) -> File:
    upload = await mine(tx, upload_id, lock=True)
    if upload.became:
        found = await files.get(tx, upload.became)
        if found is None:
            raise Problem(409, "file_deleted", "The file was deleted meanwhile")
        return found
    made = await files.arrived(
        tx, version_id=upload.id, file_id=upload.file_id, project_id=upload.project_id,
        task_id=upload.task_id, purpose=upload.purpose, name=upload.name, size=upload.size,
    )  # fmt: skip
    await tx.run(
        "UPDATE file.upload SET became = :file WHERE org_id = :org AND id = :id",
        org=org_of(tx), id=upload_id, file=made.id,
    )  # fmt: skip
    return made


async def abandon(tx: Tx, upload_id: UUID) -> None:
    """Forgets it. What arrived is erased, unless it became a file."""
    row = await tx.one(
        "DELETE FROM file.upload WHERE org_id = :org AND id = :id RETURNING handle, became",
        org=org_of(tx), id=upload_id,
    )  # fmt: skip
    if row and row.became is None:
        await doom(tx, [key_of(org_of(tx), upload_id)], row.handle)
