"""What other parts may use from the file module."""

from collections.abc import AsyncIterator, Awaitable, Callable, Collection
from datetime import datetime
from typing import NamedTuple
from uuid import UUID

from pydantic import BaseModel

from core.file import files, reading, uploads
from core.file.base import OPEN_SECONDS, PICTURE_SECONDS, State, shelf
from core.file.files import FileVersion
from core.file.happenings import FILE_MOVED
from core.file.reading import FileText
from core.file.taking import TAKING
from core.identity.public import OrgContext
from core.kit.db import Module
from core.kit.errors import not_found
from core.kit.mine import Mine, mine
from core.kit.runtime import Runtime

__all__ = [
    "FILE_MOVED",
    "TAKING",
    "FileFacts",
    "FileText",
    "ReceiptFacts",
    "SharedFile",
    "SharedVersion",
    "SharedVersions",
    "about_person",
    "drop_receipt",
    "drop_receipts",
    "file_facts",
    "is_shared",
    "open_shared",
    "picture_shared",
    "receipts",
    "share_version",
    "shared_files",
    "stored",
    "text_of",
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


async def stored(run: Runtime, org_id: UUID) -> int:
    """How much room the files of an organization take, in bytes."""
    async with run.db.transaction(Module.FILE, org_id=org_id) as tx:
        return await uploads.stored(tx)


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


async def text_of(run: Runtime, org_id: UUID, file_id: UUID, number: int) -> FileText:
    """What is written in one version of a file in the library. The first time it is asked for it is
    `waiting`: ask again until it is not. Give it only to who may see the project of the file, and
    remember that a stranger may have written it."""
    async with run.db.transaction(Module.FILE, org_id=org_id) as tx:
        found = await files.get(tx, file_id)
        if found is None or found.purpose != "library":
            raise not_found()
        for v in await files.versions(tx, file_id):
            if v.number == number:
                return await reading.of(tx, files.opened(v))
    raise not_found()


async def is_shared(
    run: Runtime, org_id: UUID, file_id: UUID, number: int, project_id: UUID
) -> bool:
    """Whether clients of this project may open exactly this version."""
    async with run.db.transaction(Module.FILE, org_id=org_id) as tx:
        found = await files.get(tx, file_id)
        if found is None or found.project_id != project_id:
            return False
        return any(v.number == number and v.shared_at for v in await files.versions(tx, file_id))


class SharedFile(BaseModel):
    """What clients see of a file: the newest version that was shared."""

    id: UUID
    number: int
    name: str
    size: int
    shared_at: datetime
    # How many pictures there are of it
    pictures: int


class SharedVersions(NamedTuple):
    newest: SharedFile
    # Everything clients may open
    numbers: list[int]


async def shared_files(run: Runtime, org_id: UUID, project_id: UUID) -> list[SharedVersions]:
    """What was shared last comes first."""
    async with run.db.transaction(Module.FILE, org_id=org_id) as tx:
        found = await files.shared_in(tx, project_id)
    of: dict[UUID, list[FileVersion]] = {}
    for v in found:
        of.setdefault(v.file_id, []).append(v)
    out = []
    for versions in of.values():
        v = max(versions, key=lambda x: x.number)
        assert v.shared_at  # noqa: S101
        out.append(
            SharedVersions(
                SharedFile(id=v.file_id, number=v.number, name=v.name, size=v.size,
                           shared_at=v.shared_at, pictures=len(v.pages)),
                [x.number for x in versions],
            )
        )  # fmt: skip
    return sorted(out, key=lambda x: (x.newest.shared_at, x.newest.id), reverse=True)


async def _shared(
    run: Runtime, org_id: UUID, project_id: UUID, file_id: UUID, number: int
) -> FileVersion:
    async with run.db.transaction(Module.FILE, org_id=org_id) as tx:
        for v in await files.shared_in(tx, project_id):
            if (v.file_id, v.number) == (file_id, number):
                return v
    raise not_found()


async def open_shared(
    run: Runtime, org_id: UUID, project_id: UUID, file_id: UUID, number: int
) -> tuple[str, str]:
    """A link to save it, and its name. For whoever may see what clients of the project see."""
    v = await _shared(run, org_id, project_id, file_id, number)
    return run.storage.download_link(files.key_of(org_id, v.id), v.name, OPEN_SECONDS), v.name


async def picture_shared(
    run: Runtime, org_id: UUID, project_id: UUID, file_id: UUID, number: int
) -> list[tuple[str, int, int]]:
    """Links to what is in it, with width and height."""
    v = await _shared(run, org_id, project_id, file_id, number)
    return [
        (run.storage.picture_link(files.key_of(org_id, v.id, i), PICTURE_SECONDS), p.width,
         p.height)
        for i, p in enumerate(v.pages)
    ]  # fmt: skip


class SharedVersion(BaseModel):
    project_id: UUID
    # Of exactly this version, whatever newer ones are called
    name: str


async def share_version(
    run: Runtime, org: OrgContext, file_id: UUID, number: int,
    check: Callable[[UUID], Awaitable[None]],
) -> SharedVersion:  # fmt: skip
    """Shows it to the clients of its project. `check` refuses who may not, by project."""
    async with shelf(run, org) as tx:
        found = await files.get(tx, file_id)
    if found is None or found.purpose == "receipt":
        raise not_found()
    await check(found.project_id)
    async with shelf(run, org) as tx:
        await files.share(tx, file_id, number, found.project_id)
        this = next(v for v in await files.versions(tx, file_id) if v.number == number)
    return SharedVersion(project_id=found.project_id, name=this.name)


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


def version_bytes(run: Runtime, org_id: UUID, version_id: UUID) -> AsyncIterator[bytes]:
    """Of a version that passed the virus check. Whether anyone may have it is for the caller."""
    return run.storage.read_on(files.key_of(org_id, version_id))


async def about_person(run: Runtime, org_id: UUID, user_id: UUID) -> Mine:
    """For their own copy."""
    return await mine(run, Module.FILE, org_id, user_id, _MINE)


_MINE = {
    "files": (
        "SELECT v.name, v.size, v.uploaded_at, f.project_id, f.task_id FROM file.version v"
        " JOIN file.file f ON f.org_id = v.org_id AND f.id = v.file_id"
        " WHERE v.org_id = :org AND v.uploaded_by = :who ORDER BY v.uploaded_at"
    ),
}
