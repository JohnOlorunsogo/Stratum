"""The records of files and their versions."""

import json
from collections.abc import Collection, Sequence
from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel

from core.file.base import BlockedFor, Checked, Preview, Purpose, State, org_of
from core.file.happenings import (
    FILE_ADDED,
    FILE_BLOCKED,
    FILE_CHANGED,
    FILE_DELETED,
    FILE_DRAWN,
    FILE_MOVED,
    FILE_READY,
    FileData,
)
from core.kit import audit, events
from core.kit.db import Tx
from core.kit.errors import Problem, not_found
from core.kit.events import EventType

MOST_VERSIONS = 500


class PageSize(BaseModel):
    width: int
    height: int


class FileVersion(BaseModel):
    id: UUID
    file_id: UUID
    number: int
    name: str
    size: int
    kind: str | None
    state: State
    blocked_for: BlockedFor | None
    checked: Checked | None
    preview: Preview
    pages: list[PageSize]
    uploaded_by: UUID
    uploaded_at: datetime
    # Since when clients on the project may open exactly this one
    shared_at: datetime | None


class File(BaseModel):
    id: UUID
    project_id: UUID
    task_id: UUID | None
    purpose: Purpose
    name: str
    created_by: UUID
    created_at: datetime
    changed_at: datetime
    version: int
    # The newest, whatever became of it
    latest: FileVersion
    # The newest that can be opened. Null while there is none
    current: int | None
    # The newest that clients see. Null while there is none
    shared: int | None


class Stale(Exception):
    def __init__(self, current: File) -> None:
        self.current = current


_FILE = (
    "SELECT f.id, f.project_id, f.task_id, f.purpose, f.name, f.created_by, f.created_at,"
    " f.changed_at, f.version, to_jsonb(v) AS latest, (SELECT max(number) FROM file.version r"
    "   WHERE r.org_id = f.org_id AND r.file_id = f.id AND r.state = 'ready') AS current,"
    " (SELECT max(number) FROM file.version r WHERE r.org_id = f.org_id AND r.file_id = f.id"
    "   AND r.shared_at IS NOT NULL) AS shared"
    " FROM file.file f JOIN LATERAL (SELECT id, file_id, number, name, size, kind, state,"
    "    blocked_for, checked, preview, pages, uploaded_by, uploaded_at, shared_at"
    "   FROM file.version WHERE org_id = f.org_id AND file_id = f.id"
    "   ORDER BY number DESC LIMIT 1) v ON true"
    " WHERE f.org_id = :org"
)


def key_of(org_id: UUID, version_id: UUID, page: int | None = None) -> str:
    """Says nothing about what it is. No link to it exists before it was checked."""
    return f"{org_id}/{version_id}" + ("" if page is None else f"/{page}")


async def get(tx: Tx, file_id: UUID, *, lock: bool = False) -> File | None:
    if lock:
        # By itself: what is read together with a lock can be from before the wait for it
        await tx.run(
            "SELECT FROM file.file WHERE org_id = :org AND id = :id FOR UPDATE",
            org=org_of(tx), id=file_id,
        )  # fmt: skip
    row = await tx.one(f"{_FILE} AND f.id = :id", org=org_of(tx), id=file_id)
    return File.model_validate(row, from_attributes=True) if row else None


async def some(tx: Tx, ids: Collection[UUID]) -> list[File]:
    rows = await tx.all(f"{_FILE} AND f.id = ANY(:ids)", org=org_of(tx), ids=list(ids))
    return [File.model_validate(r, from_attributes=True) for r in rows]


async def library(
    tx: Tx, project_id: UUID, *, task_id: UUID | None, words: str | None, limit: int,
    before: tuple[datetime, UUID] | None,
) -> list[File]:  # fmt: skip
    """What changed last comes first."""
    rows = await tx.all(
        f"{_FILE} AND f.project_id = :p AND f.purpose = 'library'"
        " AND (CAST(:task AS uuid) IS NULL OR f.task_id = :task)"
        " AND (CAST(:words AS text) IS NULL OR f.name ILIKE :words)"
        " AND (CAST(:at AS timestamptz) IS NULL OR (f.changed_at, f.id) < (:at, CAST(:id AS uuid)))"
        " ORDER BY f.changed_at DESC, f.id DESC LIMIT :limit",
        org=org_of(tx), p=project_id, task=task_id, limit=limit,
        words=f"%{_plain(words)}%" if words else None,
        at=before[0] if before else None, id=before[1] if before else None,
    )  # fmt: skip
    return [File.model_validate(r, from_attributes=True) for r in rows]


def _plain(words: str) -> str:
    return words.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


async def versions(tx: Tx, file_id: UUID) -> list[FileVersion]:
    rows = await tx.all(
        "SELECT * FROM file.version WHERE org_id = :org AND file_id = :id ORDER BY number DESC",
        org=org_of(tx), id=file_id,
    )  # fmt: skip
    return [FileVersion.model_validate(r, from_attributes=True) for r in rows]


def opened(v: FileVersion) -> FileVersion:
    """Nothing is made of one before it was checked: no link, no text."""
    if v.state == "scanning":
        raise Problem(409, "still_checking", "This file is still being checked for viruses")
    if v.state == "blocked":
        raise Problem(409, "file_blocked", "This file was blocked", reason=v.blocked_for)
    return v


async def tell(tx: Tx, kind: EventType[FileData], f: File, number: int | None = None,
               changed: Sequence[str] = (), by: UUID | None = None) -> None:  # fmt: skip
    await events.emit(
        tx, kind, subject=f.id, key=f.project_id,
        data=FileData(
            version=f.version, changed=list(changed), task_id=f.task_id, number=number,
            receipt=f.purpose == "receipt", uploaded_by=by,
        ),
    )  # fmt: skip


async def _again(tx: Tx, file_id: UUID) -> File:
    found = await get(tx, file_id)
    assert found  # noqa: S101
    return found


async def arrived(
    tx: Tx, *, version_id: UUID, file_id: UUID | None, project_id: UUID, task_id: UUID | None,
    purpose: Purpose, name: str, size: int,
) -> File:  # fmt: skip
    """All of it is in the storage. Nobody can open it until it was checked."""
    number = 1
    if file_id:
        now = await get(tx, file_id, lock=True)
        if now is None:
            raise Problem(409, "file_deleted", "The file was deleted meanwhile")
        number = now.latest.number + 1
        if number > MOST_VERSIONS:
            raise Problem(409, "too_many_versions", f"A file has at most {MOST_VERSIONS} versions")
        await tx.run(
            "UPDATE file.file SET changed_at = now(), version = version + 1"
            " WHERE org_id = :org AND id = :id",
            org=org_of(tx), id=file_id,
        )  # fmt: skip
    else:
        # The first version shares its id, so completing an upload twice cannot make two files
        file_id = version_id
        await tx.run(
            "INSERT INTO file.file (org_id, id, project_id, task_id, purpose, name, created_by)"
            " VALUES (:org, :id, :p, :task, :purpose, :name, :me)",
            org=org_of(tx), id=file_id, p=project_id, task=task_id, purpose=purpose, name=name,
            me=tx.user_id,
        )  # fmt: skip
    await tx.run(
        "INSERT INTO file.version (org_id, id, file_id, number, name, size, uploaded_by)"
        " VALUES (:org, :id, :file, :number, :name, :size, :me)",
        org=org_of(tx), id=version_id, file=file_id, number=number, name=name, size=size,
        me=tx.user_id,
    )  # fmt: skip
    made = await _again(tx, file_id)
    await tell(tx, FILE_ADDED, made, number)
    return made


async def change(tx: Tx, file_id: UUID, version: int, values: dict[str, Any]) -> File:
    now = await get(tx, file_id, lock=True)
    if now is None:
        raise not_found()
    if now.version != version:
        raise Stale(now)
    new = {f: v for f, v in values.items() if getattr(now, f) != v}
    if not new:
        return now
    await tx.run(
        f"UPDATE file.file SET {', '.join(f'{f} = :{f}' for f in new)},"  # noqa: S608
        " version = version + 1 WHERE org_id = :org AND id = :id",
        org=org_of(tx), id=file_id, **new,
    )  # fmt: skip
    if "name" in new:
        # Older ones keep what they were called then
        await tx.run(
            "UPDATE file.version SET name = :name"
            " WHERE org_id = :org AND file_id = :id AND number = :n",
            org=org_of(tx), id=file_id, name=new["name"], n=now.current or now.latest.number,
        )  # fmt: skip
    after = await _again(tx, file_id)
    await tell(tx, FILE_CHANGED, after, changed=list(new))
    return after


async def share(
    tx: Tx, file_id: UUID, number: int, project_id: UUID, *, wanted: bool = True
) -> File:
    """One version, with the clients of the project. Newer ones stay internal until they are shared
    too, and so do older ones. Say the project the right to do so was checked for: the file may
    just have gone to another one."""
    now = await get(tx, file_id, lock=True)
    if now is None or now.project_id != project_id:
        raise not_found()
    if now.purpose == "receipt":
        raise Problem(409, "receipt", "A receipt belongs to an expense, which clients never see")
    row = await tx.one(
        "SELECT state, shared_at FROM file.version"
        " WHERE org_id = :org AND file_id = :id AND number = :n",
        org=org_of(tx), id=file_id, n=number,
    )  # fmt: skip
    if row is None:
        raise not_found()
    if (row.shared_at is not None) == wanted:
        return now
    if row.state != "ready":
        raise Problem(409, "not_ready", "Only a file that was checked can be shared")
    await tx.run(
        "UPDATE file.version SET shared_at = CASE WHEN :wanted THEN now() END,"
        " shared_by = CASE WHEN :wanted THEN CAST(:me AS uuid) END"
        " WHERE org_id = :org AND file_id = :id AND number = :n",
        org=org_of(tx), id=file_id, n=number, me=tx.user_id, wanted=wanted,
    )  # fmt: skip
    await tx.run(
        "UPDATE file.file SET version = version + 1 WHERE org_id = :org AND id = :id",
        org=org_of(tx), id=file_id,
    )  # fmt: skip
    after = await _again(tx, file_id)
    await tell(tx, FILE_CHANGED, after, number, changed=["shared"])
    await audit.record(
        tx, "item.shared" if wanted else "item.unshared", target=file_id, kind="file",
        project=str(now.project_id), version=str(number),
    )  # fmt: skip
    return after


async def shared_in(tx: Tx, project_id: UUID) -> list[FileVersion]:
    """Every shared version in the library of a project, and no other."""
    rows = await tx.all(
        "SELECT v.* FROM file.version v JOIN file.file f"
        "   ON f.org_id = v.org_id AND f.id = v.file_id"
        " WHERE f.org_id = :org AND f.project_id = :p AND f.purpose = 'library'"
        "   AND v.shared_at IS NOT NULL AND v.state = 'ready'",
        org=org_of(tx), p=project_id,
    )  # fmt: skip
    return [FileVersion.model_validate(r, from_attributes=True) for r in rows]


async def doom(tx: Tx, keys: Collection[str], handle: str | None = None) -> None:
    """The storage erases them soon after this is final."""
    for key in keys:
        await tx.run(
            "INSERT INTO file.doomed (org_id, key, handle) VALUES (:org, :key, :handle)"
            " ON CONFLICT DO NOTHING",
            org=org_of(tx), key=key, handle=handle,
        )  # fmt: skip


async def delete(tx: Tx, file_id: UUID, *, any_file: bool) -> None:
    """With all versions, for good."""
    now = await get(tx, file_id, lock=True)
    if now is None:
        raise not_found()
    all_ = await versions(tx, file_id)
    if not any_file and any(v.uploaded_by != tx.user_id for v in all_):
        raise Problem(403, "not_allowed", "Only a lead or manager can delete what others uploaded")
    for v in all_:
        await doom(tx, [key_of(org_of(tx), v.id, p) for p in (None, *range(len(v.pages)))])
    await tx.run(
        "DELETE FROM file.file WHERE org_id = :org AND id = :id", org=org_of(tx), id=file_id
    )
    if now.purpose == "library":
        await audit.record(
            tx, "file.deleted", target=file_id, kind="file",
            project=str(now.project_id), versions=str(len(all_)),
        )  # fmt: skip
    gone = now.model_copy(update={"version": now.version + 1})
    await tell(tx, FILE_DELETED, gone)


async def loosen(tx: Tx, file_id: UUID) -> None:
    """Its task is gone for good, and it stays with the project."""
    if await tx.run(
        "UPDATE file.file SET task_id = NULL, version = version + 1"
        " WHERE org_id = :org AND id = :id AND task_id IS NOT NULL",
        org=org_of(tx), id=file_id,
    ):  # fmt: skip
        await tell(tx, FILE_CHANGED, await _again(tx, file_id), changed=["task_id"])


async def move(tx: Tx, task_id: UUID, project_id: UUID) -> None:
    """The files of a task go with it to another project, where nobody outside may see them yet."""
    await tx.run(
        "UPDATE file.version v SET shared_at = NULL, shared_by = NULL FROM file.file f"
        " WHERE f.org_id = :org AND f.task_id = :task AND f.project_id <> :p"
        " AND v.org_id = f.org_id AND v.file_id = f.id AND v.shared_at IS NOT NULL",
        org=org_of(tx), task=task_id, p=project_id,
    )  # fmt: skip
    rows = await tx.all(
        "UPDATE file.file SET project_id = :p, version = version + 1"
        " WHERE org_id = :org AND task_id = :task AND project_id <> :p RETURNING id",
        org=org_of(tx), task=task_id, p=project_id,
    )  # fmt: skip
    for f in await some(tx, [r.id for r in rows]):
        await tell(tx, FILE_MOVED, f)


async def of_task(tx: Tx, task_id: UUID) -> list[UUID]:
    rows = await tx.all(
        "SELECT id FROM file.file WHERE org_id = :org AND task_id = :task",
        org=org_of(tx), task=task_id,
    )  # fmt: skip
    return [r.id for r in rows]


async def purge(tx: Tx, project_id: UUID, purpose: Purpose, *, keep: Collection[UUID] = ()) -> None:
    """The project is gone for good, so nobody is told of each file."""
    which = {"org": org_of(tx), "p": project_id, "purpose": purpose, "keep": list(keep)}
    rows = await tx.all(
        "SELECT v.id, v.pages FROM file.version v JOIN file.file f"
        " ON f.org_id = v.org_id AND f.id = v.file_id"
        " WHERE f.org_id = :org AND f.project_id = :p AND f.purpose = :purpose"
        " AND f.id <> ALL(CAST(:keep AS uuid[]))",
        **which,
    )
    for r in rows:
        await doom(tx, [key_of(org_of(tx), r.id, p) for p in (None, *range(len(r.pages)))])
    await tx.run(
        "DELETE FROM file.file WHERE org_id = :org AND project_id = :p AND purpose = :purpose"
        " AND id <> ALL(CAST(:keep AS uuid[]))",
        **which,
    )


# --- for the jobs --------------------------------------------------------------


async def found_clean(
    tx: Tx, version_id: UUID, *, kind: str, checksum: bytes, checked: Checked, draw: bool
) -> bool:
    """Opens it to those who may see the file. False if it is gone meanwhile."""
    row = await tx.one(
        "UPDATE file.version SET state = 'ready', kind = :kind, checksum = :sum,"
        " checked = :checked, preview = CASE WHEN :draw THEN 'waiting' ELSE 'none' END,"
        " next_try = now(), tries = 0"
        " WHERE org_id = :org AND id = :id AND state = 'scanning'"
        " RETURNING file_id, number, name, uploaded_by",
        org=org_of(tx), id=version_id, kind=kind, sum=checksum, checked=checked, draw=draw,
    )  # fmt: skip
    if row is None:
        return False
    # An older one can be ready after a newer one
    await tx.run(
        "UPDATE file.file f SET name = :name, version = version + 1"
        " WHERE org_id = :org AND id = :id AND NOT EXISTS (SELECT FROM file.version v"
        "   WHERE v.org_id = f.org_id AND v.file_id = f.id AND v.state = 'ready'"
        "   AND v.number > :n)",
        org=org_of(tx), id=row.file_id, name=row.name, n=row.number,
    )  # fmt: skip
    await tell(tx, FILE_READY, await _again(tx, row.file_id), row.number, by=row.uploaded_by)
    return True


async def found_bad(tx: Tx, version_id: UUID, why: BlockedFor) -> None:
    """What was uploaded is erased. That it was there, and why it is not, stays."""
    row = await tx.one(
        "UPDATE file.version SET state = 'blocked', blocked_for = :why"
        " WHERE org_id = :org AND id = :id AND state = 'scanning'"
        " RETURNING file_id, number, uploaded_by",
        org=org_of(tx), id=version_id, why=why,
    )  # fmt: skip
    if row is None:
        return
    await doom(tx, [key_of(org_of(tx), version_id)])
    f = await _again(tx, row.file_id)
    await audit.record(
        tx, "file.blocked", target=f.id, kind="file",
        project=str(f.project_id), version=str(row.number), reason=why,
    )  # fmt: skip
    await tell(tx, FILE_BLOCKED, f, row.number, by=row.uploaded_by)


async def drawn(tx: Tx, version_id: UUID, pages: Sequence[PageSize] | None) -> bool:
    """None when no preview could be made. False if the file is gone meanwhile."""
    row = await tx.one(
        "UPDATE file.version SET preview = :state, pages = CAST(:pages AS jsonb)"
        " WHERE org_id = :org AND id = :id AND preview = 'waiting' RETURNING file_id, number",
        org=org_of(tx), id=version_id, state="ready" if pages else "failed",
        pages=json.dumps([p.model_dump() for p in pages or ()]),
    )  # fmt: skip
    if row is None:
        return False
    await tell(tx, FILE_DRAWN, await _again(tx, row.file_id), row.number)
    return True
