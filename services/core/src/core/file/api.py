"""The files of a project: uploads, versions, links to open them, and pictures of what is in them.

All of it is internal: a client gets what was shared with them through the portal, never here."""

import asyncio
from collections.abc import Sequence
from datetime import datetime
from typing import Annotated, Self
from uuid import UUID, uuid7

from fastapi import APIRouter, Query, Response
from pydantic import AfterValidator, BaseModel, Field, StringConstraints, model_validator

from core.collaboration.public import files_on_record
from core.file import files, uploads
from core.file.base import (
    OPEN_SECONDS,
    PICTURE_SECONDS,
    Purpose,
    Repeatable,
    Version,
    shelf,
)
from core.file.files import File, FileVersion, PageSize, Stale, key_of
from core.file.kinds import clean_name, is_program
from core.file.uploads import AHEAD, LINK_SECONDS, MOST, MOST_OPEN, Upload
from core.identity.public import InOrg, OrgContext, head_count, names
from core.kit.api import Body, Limit, Page, conflict, decode_cursor, encode_cursor, etag
from core.kit.errors import Problem, not_found
from core.kit.limits import Rule
from core.kit.runtime import Run, Runtime
from core.work.public import project_facts, task_facts

router = APIRouter(prefix="/v1/orgs/{org_id}", tags=["files"])

UPLOADS = Rule("uploads", 600, 3600)

FileName = Annotated[
    str, StringConstraints(min_length=1, max_length=1000), AfterValidator(clean_name)
]


class NewUpload(Body):
    """A new file in a project, or a new version of one."""

    project_id: UUID | None = None
    task_id: UUID | None = None
    file_id: UUID | None = None
    purpose: Purpose = "library"
    name: FileName
    size: Annotated[int, Field(ge=1)]

    @model_validator(mode="after")
    def _one_place(self) -> Self:
        if (self.project_id is None) == (self.file_id is None):
            raise ValueError("send either project_id or file_id")
        if self.file_id and (self.task_id or "purpose" in self.model_fields_set):
            raise ValueError("a new version stays where its file is")
        if self.purpose == "receipt" and self.task_id:
            raise ValueError("a receipt belongs to an expense, not to a task")
        return self


class PartLink(BaseModel):
    number: int
    size: int
    url: str


class UploadView(BaseModel):
    id: UUID
    name: str
    size: int
    # Every part has this many bytes, except the last
    part_size: int
    # How many have arrived, and how many there are
    arrived: int
    parts: int
    # Where to send the next missing parts, each with PUT. Ask again for more
    links: list[PartLink]
    expires_at: datetime


class VersionView(FileVersion):
    person: str


class FileView(File):
    latest: VersionView
    # Of the task it was added to, unless that is deleted
    task_title: str | None
    task_number: int | None
    may_change: bool
    may_delete: bool


class FileChange(Body):
    name: FileName | None = None
    # Null takes it off its task. It stays in the library
    task_id: UUID | None = None

    @model_validator(mode="after")
    def _named(self) -> Self:
        if "name" in self.model_fields_set and self.name is None:
            raise ValueError("a file needs a name")
        return self


class FileVersions(BaseModel):
    items: list[VersionView]


class Opened(BaseModel):
    # Works for a few minutes, and only to save the file
    url: str
    name: str


class Picture(PageSize):
    url: str


class Pictures(BaseModel):
    # The first pages, as pictures
    items: list[Picture]


async def _project(run: Runtime, org: OrgContext, project_id: UUID, *, change: bool) -> bool:
    """Lets those through who may see the project's files, or add to them. Says whether it is
    open."""
    obj = f"project:{project_id}"
    if change:
        await run.authz.require_change(
            org.user_id, "can_edit_own_task", obj, visible="can_view_internal"
        )
    else:
        await run.authz.require_read(org.user_id, "can_view_internal", obj)
    project = (await project_facts(run, org.org_id, [project_id])).get(project_id)
    if project is None:
        raise not_found()
    if change and project.archived:
        raise Problem(409, "project_archived", "This project is archived, so it cannot be changed")
    return not project.archived


async def _file(run: Runtime, org: OrgContext, file_id: UUID, *, change: bool = False) -> File:
    async with shelf(run, org) as tx:
        found = await files.get(tx, file_id)
    if found is None:
        raise not_found()
    if found.purpose == "receipt" and found.created_by != org.user_id:
        # As with the expense it belongs to
        await run.authz.require_read(org.user_id, "can_view_budget", f"project:{found.project_id}")
    await _project(run, org, found.project_id, change=change)
    return found


async def _ready(run: Runtime, org: OrgContext, file_id: UUID, number: int) -> FileVersion:
    """The only way to a link. Nothing gets one before it was checked."""
    await _file(run, org, file_id)
    async with shelf(run, org) as tx:
        found = next((v for v in await files.versions(tx, file_id) if v.number == number), None)
    if found is None:
        raise not_found()
    if found.state == "scanning":
        raise Problem(409, "still_checking", "This file is still being checked for viruses")
    if found.state == "blocked":
        raise Problem(409, "file_blocked", "This file was blocked", reason=found.blocked_for)
    return found


async def _views(run: Runtime, org: OrgContext, found: Sequence[File]) -> list[FileView]:
    projects = sorted({f.project_id for f in found})
    objects = [f"project:{p}" for p in projects]
    people, tasks, facts, may_add, may_all = await asyncio.gather(
        names(run, org.org_id, {f.latest.uploaded_by for f in found}),
        task_facts(run, org.org_id, {f.task_id for f in found if f.task_id}),
        project_facts(run, org.org_id, projects),
        run.authz.which(org.user_id, "can_edit_own_task", objects),
        run.authz.which(org.user_id, "can_edit_any_task", objects),
    )
    out = []
    for f in found:
        key = f"project:{f.project_id}"
        live = f.project_id in facts and not facts[f.project_id].archived
        mine = f.created_by == org.user_id and key in may_add
        task = tasks.get(f.task_id) if f.task_id else None
        if task and task.project_id != f.project_id:
            # On its way to another project
            task = None
        out.append(
            FileView(
                **f.model_dump(exclude={"latest"}),
                latest=VersionView(
                    **f.latest.model_dump(), person=people.get(f.latest.uploaded_by, "")
                ),
                task_title=task.title if task else None, task_number=task.number if task else None,
                may_change=live and (mine or key in may_all),
                may_delete=live and (mine or key in may_all),
            )
        )  # fmt: skip
    return out


async def _view(run: Runtime, org: OrgContext, found: File) -> FileView:
    return (await _views(run, org, [found]))[0]


async def _in_project(run: Runtime, org: OrgContext, project_id: UUID, task_id: UUID) -> None:
    task = (await task_facts(run, org.org_id, [task_id])).get(task_id)
    if task is None or task.project_id != project_id:
        raise Problem(422, "unknown_task", "There is no such task in this project")


async def _upload(run: Runtime, org: OrgContext, upload: Upload) -> UploadView:
    key = key_of(org.org_id, upload.id)
    arrived = (
        set(range(1, upload.count + 1))
        if upload.became
        else {p.number for p in upload.whole(await run.storage.parts(key, upload.handle))}
    )
    missing = [n for n in range(1, upload.count + 1) if n not in arrived][:AHEAD]
    return UploadView(
        id=upload.id, name=upload.name, size=upload.size, part_size=upload.part_size,
        arrived=len(arrived), parts=upload.count, expires_at=upload.expires_at,
        links=[
            PartLink(
                number=n, size=upload.size_of(n),
                url=run.storage.part_link(key, upload.handle, n, upload.size_of(n), LINK_SECONDS),
            )
            for n in missing
        ],
    )  # fmt: skip


# --- uploads -------------------------------------------------------------------


@router.post("/uploads", status_code=201, operation_id="startUpload")
async def start_upload(body: NewUpload, org: InOrg, run: Run, repeat: Repeatable) -> UploadView:
    """Then send each part to its link, ask for more links until all have arrived, and complete."""
    if body.file_id:
        file = await _file(run, org, body.file_id, change=True)
        project_id, task_id, purpose = file.project_id, file.task_id, file.purpose
        if purpose == "receipt":
            raise Problem(409, "receipt", "Give the expense a new receipt instead")
    else:
        assert body.project_id  # noqa: S101
        project_id, task_id, purpose = body.project_id, body.task_id, body.purpose
        await _project(run, org, project_id, change=True)
        if task_id:
            await _in_project(run, org, project_id, task_id)
    if body.size > MOST:
        raise Problem(413, "file_too_large", "A file can have at most 5 GB", most=MOST)
    if is_program(body.name):
        raise Problem(422, "program", "Programs cannot be uploaded. A document or an archive can")
    await run.limits.hit(UPLOADS, str(org.user_id))
    upload_id = uuid7()
    people, _ = await head_count(run, org.org_id)

    async def begin() -> UploadView:
        await uploads.one_at_a_time(tx)
        org.standing.room("storage", people, await uploads.stored(tx) + body.size)
        if await uploads.open_count(tx) >= MOST_OPEN:
            raise Problem(409, "too_many_uploads", "Finish or cancel some of your uploads first")
        # Last, and if saving it fails nothing has been sent there yet
        handle = await run.storage.begin(key_of(org.org_id, upload_id))
        made = await uploads.start(
            tx, upload_id=upload_id, handle=handle, project_id=project_id, task_id=task_id,
            purpose=purpose, file_id=body.file_id, name=body.name, size=body.size,
        )  # fmt: skip
        return await _upload(run, org, made)

    async with shelf(run, org) as tx:
        return await repeat.run(tx, body, UploadView, begin)


async def _mine(run: Runtime, org: OrgContext, upload_id: UUID) -> Upload:
    """Only by who began it, and only as long as they may add files there."""
    async with shelf(run, org) as tx:
        found = await uploads.mine(tx, upload_id)
    await _project(run, org, found.project_id, change=True)
    return found


@router.get("/uploads/{upload_id}", operation_id="getUpload")
async def get_upload(upload_id: UUID, org: InOrg, run: Run) -> UploadView:
    """What has arrived, and where to send the rest. An upload can go on for 7 days."""
    return await _upload(run, org, await _mine(run, org, upload_id))


@router.post("/uploads/{upload_id}/complete", operation_id="completeUpload")
async def complete_upload(upload_id: UUID, org: InOrg, run: Run) -> FileView:
    """Makes it a file. It can be opened once it was checked. Fine to send twice."""
    upload = await _mine(run, org, upload_id)
    if not upload.became:
        await uploads.join(run.storage, org.org_id, upload)
    async with shelf(run, org) as tx:
        made = await uploads.complete(tx, upload_id)
    return await _view(run, org, made)


@router.delete("/uploads/{upload_id}", status_code=204, operation_id="cancelUpload")
async def cancel_upload(upload_id: UUID, org: InOrg, run: Run) -> None:
    async with shelf(run, org) as tx:
        await uploads.mine(tx, upload_id, lock=True)
        await uploads.abandon(tx, upload_id)


# --- files ---------------------------------------------------------------------


@router.get("/files", operation_id="listFiles")
async def list_files(
    org: InOrg, run: Run, project_id: UUID, task_id: UUID | None = None,
    q: Annotated[str | None, Query(max_length=200)] = None, limit: Limit = 50,
    cursor: str | None = None,
) -> Page[FileView]:  # fmt: skip
    """All files of a project, whatever task they were added to. What changed last comes first."""
    await _project(run, org, project_id, change=False)
    before = decode_cursor(cursor, (datetime.fromisoformat, UUID)) if cursor else None
    async with shelf(run, org) as tx:
        found = await files.library(
            tx, project_id, task_id=task_id, words=q, limit=limit + 1,
            before=(before[0], before[1]) if before else None,
        )  # fmt: skip
    page = found[:limit]
    return Page(
        items=await _views(run, org, page),
        next_cursor=encode_cursor(page[-1].changed_at, page[-1].id) if len(found) > limit else None,
    )


@router.get("/files/{file_id}", operation_id="getFile")
async def get_file(file_id: UUID, org: InOrg, run: Run, response: Response) -> FileView:
    found = await _file(run, org, file_id)
    response.headers["ETag"] = etag(found.version)
    return await _view(run, org, found)


async def _changeable(run: Runtime, org: OrgContext, file_id: UUID) -> tuple[File, bool]:
    """With whether the person may change everyone's."""
    found = await _file(run, org, file_id, change=True)
    any_file = await run.authz.allowed(
        org.user_id, "can_edit_any_task", f"project:{found.project_id}", change=True
    )
    if found.purpose == "receipt":
        raise Problem(409, "receipt", "A receipt changes with its expense")
    if not any_file and found.created_by != org.user_id:
        raise Problem(403, "not_allowed", "Only who added it, a lead or a manager can do this")
    return found, any_file


@router.patch("/files/{file_id}", operation_id="changeFile")
async def change_file(
    file_id: UUID, body: FileChange, org: InOrg, run: Run, version: Version, response: Response
) -> FileView:
    """Its name, or the task it belongs to."""
    now, _ = await _changeable(run, org, file_id)
    if body.task_id:
        await _in_project(run, org, now.project_id, body.task_id)
    if body.name and is_program(body.name):
        raise Problem(422, "program", "A file cannot be named like a program")
    try:
        async with shelf(run, org) as tx:
            made = await files.change(tx, file_id, version, body.model_dump(exclude_unset=True))
    except Stale as e:
        raise conflict(await _view(run, org, e.current), e.current.version) from e
    response.headers["ETag"] = etag(made.version)
    return await _view(run, org, made)


@router.delete("/files/{file_id}", status_code=204, operation_id="deleteFile")
async def delete_file(file_id: UUID, org: InOrg, run: Run) -> None:
    """With all its versions, for good. Not once a client has decided on one of them."""
    _, any_file = await _changeable(run, org, file_id)
    if await files_on_record(run, org.org_id, [file_id]):
        raise Problem(409, "on_record", "A client has decided on this file, so it stays on record")
    async with shelf(run, org) as tx:
        await files.delete(tx, file_id, any_file=any_file)


@router.get("/files/{file_id}/versions", operation_id="listFileVersions")
async def list_file_versions(file_id: UUID, org: InOrg, run: Run) -> FileVersions:
    """The newest first."""
    await _file(run, org, file_id)
    async with shelf(run, org) as tx:
        found = await files.versions(tx, file_id)
    people = await names(run, org.org_id, {v.uploaded_by for v in found})
    return FileVersions(
        items=[VersionView(**v.model_dump(), person=people.get(v.uploaded_by, "")) for v in found]
    )


async def _shareable(run: Runtime, org: OrgContext, file_id: UUID) -> UUID:
    """Returns its project."""
    found = await _file(run, org, file_id)
    await run.authz.require_change(
        org.user_id, "can_share_with_client", f"project:{found.project_id}",
        visible="can_view_internal",
    )  # fmt: skip
    await _project(run, org, found.project_id, change=True)
    return found.project_id


@router.post("/files/{file_id}/versions/{number}/share", operation_id="shareFile")
async def share_file(file_id: UUID, number: int, org: InOrg, run: Run) -> FileView:
    """Lets the project's clients open exactly this version."""
    project_id = await _shareable(run, org, file_id)
    async with shelf(run, org) as tx:
        made = await files.share(tx, file_id, number, project_id)
    return await _view(run, org, made)


@router.post("/files/{file_id}/versions/{number}/unshare", operation_id="unshareFile")
async def unshare_file(file_id: UUID, number: int, org: InOrg, run: Run) -> FileView:
    project_id = await _shareable(run, org, file_id)
    async with shelf(run, org) as tx:
        made = await files.share(tx, file_id, number, project_id, wanted=False)
    return await _view(run, org, made)


@router.get("/files/{file_id}/versions/{number}/link", operation_id="openFile")
async def open_file(file_id: UUID, number: int, org: InOrg, run: Run) -> Opened:
    """A link to save it. Refused until it was checked, and for good if something was found."""
    found = await _ready(run, org, file_id, number)
    return Opened(
        url=run.storage.download_link(key_of(org.org_id, found.id), found.name, OPEN_SECONDS),
        name=found.name,
    )


@router.get("/files/{file_id}/versions/{number}/pictures", operation_id="previewFile")
async def preview_file(file_id: UUID, number: int, org: InOrg, run: Run) -> Pictures:
    """What is in it, drawn here. Empty when it has no preview."""
    found = await _ready(run, org, file_id, number)
    return Pictures(
        items=[
            Picture(
                url=run.storage.picture_link(key_of(org.org_id, found.id, i), PICTURE_SECONDS),
                **size.model_dump(),
            )
            for i, size in enumerate(found.pages)
        ]
    )
