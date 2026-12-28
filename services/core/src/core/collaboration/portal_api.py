"""The client portal. Clients call nothing else, and every answer is built field by field: a new
field somewhere inside stays inside. Those who work on the project get the same answers, to see what
their client sees."""

import asyncio
from collections.abc import Sequence
from datetime import date, datetime
from typing import Annotated, Any, Self
from uuid import UUID

from fastapi import APIRouter, Response
from pydantic import AfterValidator, BaseModel, model_validator

from core.collaboration import approvals, comments
from core.collaboration.approvals import Approval, Decision
from core.collaboration.approvals_api import Answer, decide
from core.collaboration.base import About, Matter, Repeatable, Version, talk
from core.collaboration.comments import Comment, Stale
from core.collaboration.happenings import Standing
from core.file.public import SharedFile, open_shared, picture_shared, shared_files
from core.identity.public import (
    InOrg,
    OrgContext,
    PersonPicture,
    names,
    org_name,
    pictures_of,
    roles_of,
)
from core.kit.api import Body, Limit, Page, conflict, decode_cursor, encode_cursor, etag
from core.kit.errors import Problem, not_found
from core.kit.rich_text import Message, mentioned
from core.kit.runtime import Run, Runtime
from core.work.public import ClientItem, ClientProject, client_items, client_projects, client_sees

router = APIRouter(prefix="/portal")

# More than any project was asked, with a long way to go
MOST_APPROVALS = 500


class PortalRound(BaseModel):
    number: int
    file_version: int | None
    # The version can still be opened
    can_open: bool
    title: str
    due_on: date | None
    note: str | None
    wanted_by: date | None
    asked_by: str
    asked_at: datetime
    decision: Decision | None
    decided_by: str | None
    decided_at: datetime | None
    reason: str | None


class PortalApproval(BaseModel):
    id: UUID
    about: Matter
    about_id: UUID
    state: Standing
    # Newest first, without those that were taken back
    rounds: list[PortalRound]


class PortalProject(BaseModel):
    id: UUID
    name: str
    client: str | None
    lead: str | None
    status: str
    start_on: date | None
    due_on: date | None
    archived: bool
    shared: int
    shared_done: int
    # Approvals and shared tasks on which it is the client's turn
    waiting: int


class PortalView(PortalProject):
    organization: str
    # Whether the caller is the client. For everyone else this is a preview
    acting: bool
    items: list[ClientItem]
    files: list[SharedFile]
    approvals: list[PortalApproval]


class PortalProjects(BaseModel):
    items: list[PortalProject]


class PortalNamed(BaseModel):
    id: UUID
    name: str


class PortalComment(BaseModel):
    id: UUID
    author: str
    author_id: UUID
    # Whether a client wrote it
    by_client: bool
    # Null once deleted
    body: dict[str, Any] | None
    named: list[PortalNamed]
    created_at: datetime
    edited_at: datetime | None
    version: int
    may_edit: bool


class PortalThread(PortalComment):
    replies: list[PortalComment]


class PortalTalk(Page[PortalThread]):
    # Of those who wrote what is on this page, and have one
    pictures: list[PersonPicture]


def _nobody(body: dict[str, Any]) -> dict[str, Any]:
    if mentioned(body):
        raise ValueError("everyone on the project reads this already")
    return body


Said = Annotated[Message, AfterValidator(_nobody)]


class PortalSay(Body):
    """About a shared task or file, or about the project. A reply goes where its thread is."""

    task_id: UUID | None = None
    file_id: UUID | None = None
    reply_to: UUID | None = None
    body: Said

    @model_validator(mode="after")
    def _one_place(self) -> Self:
        if sum(x is not None for x in (self.task_id, self.file_id, self.reply_to)) > 1:
            raise ValueError("send at most one of task_id, file_id and reply_to")
        return self


class PortalChange(Body):
    body: Said


async def _project(run: Runtime, org: OrgContext, project_id: UUID) -> tuple[ClientProject, bool]:
    """As clients see it, and whether the caller is one of them."""
    obj = f"project:{project_id}"
    await run.authz.require_read(org.user_id, "can_view", obj)
    found, acting = await asyncio.gather(
        client_projects(run, org, [project_id]),
        run.authz.allowed(org.user_id, "can_approve_deliverable", obj, change=False),
    )
    if not found:
        raise not_found()
    return found[0], acting


async def _acting(run: Runtime, org: OrgContext, project_id: UUID) -> None:
    """Only clients do anything here. The team has its own screens."""
    await run.authz.require_change(
        org.user_id, "can_approve_deliverable", f"project:{project_id}", visible="can_view"
    )
    found, _ = await _project(run, org, project_id)
    if found.archived:
        raise Problem(409, "project_archived", "This project is archived, so it cannot be changed")


def _plain(p: ClientProject, lead: str | None, approvals_open: int) -> dict[str, Any]:
    return {
        "id": p.id, "name": p.name, "client": p.client, "lead": lead, "status": p.status,
        "start_on": p.start_on, "due_on": p.due_on, "archived": p.archived, "shared": p.shared,
        "shared_done": p.shared_done,
        "waiting": 0 if p.archived else p.waiting + approvals_open,
    }  # fmt: skip


@router.get("/projects", operation_id="listPortalProjects")
async def list_portal_projects(org: InOrg, run: Run) -> PortalProjects:
    """Those the caller is the client of."""
    found = await client_projects(run, org)
    async with talk(run, org) as tx:
        open_ = await approvals.open_in(tx, [p.id for p in found])
    leads = await names(run, org.org_id, {p.lead_id for p in found if p.lead_id})
    return PortalProjects(
        items=[
            PortalProject(**_plain(p, leads.get(p.lead_id) if p.lead_id else None,
                                   open_.get(p.id, 0)))
            for p in found
        ]
    )  # fmt: skip


@router.get("/projects/{project_id}", operation_id="getPortal")
async def get_portal(project_id: UUID, org: InOrg, run: Run) -> PortalView:
    """All that clients see of it."""
    project, acting = await _project(run, org, project_id)

    async def asked() -> list[Approval]:
        async with talk(run, org) as tx:
            return await approvals.of_project(tx, project_id, MOST_APPROVALS)

    found, items, files, organization = await asyncio.gather(
        asked(),
        client_items(run, org.org_id, project_id),
        shared_files(run, org.org_id, project_id),
        org_name(run, org.org_id),
    )
    shown = await _approvals(run, org, found, items, files)
    leads = await names(run, org.org_id, {project.lead_id} if project.lead_id else set())
    return PortalView(
        **_plain(
            project, leads.get(project.lead_id) if project.lead_id else None,
            sum(a.state == "asked" for a in shown),
        ),
        organization=organization, acting=acting, items=items,
        files=[f.newest for f in files], approvals=shown,
    )  # fmt: skip


async def _approvals(
    run: Runtime, org: OrgContext, found: Sequence[Approval], items: Sequence[ClientItem],
    files: Sequence[Any],
) -> list[PortalApproval]:  # fmt: skip
    people = await names(run, org.org_id, {r.asked_by for a in found for r in a.rounds})
    can_open = {(f.newest.id, n) for f in files for n in f.numbers}
    out = []
    for a in found:
        state = a.standing
        # Asked and taken back: as if it had never been
        if state is None:
            continue
        out.append(
            PortalApproval(
                id=a.id, about=a.about, about_id=a.about_id, state=state,
                rounds=[
                    PortalRound(
                        number=r.number, file_version=r.file_version,
                        can_open=(a.about_id, r.file_version) in can_open,
                        title=r.title, due_on=r.due_on, note=r.note, wanted_by=r.wanted_by,
                        asked_by=people.get(r.asked_by, ""), asked_at=r.asked_at,
                        decision=None if r.state == "asked" else r.state,
                        decided_by=r.decided_name, decided_at=r.decided_at, reason=r.reason,
                    )
                    for r in a.rounds
                    if r.state != "withdrawn"
                ],
            )
        )  # fmt: skip
    return out


@router.post("/approvals/{approval_id}/decide", status_code=204, operation_id="decideApproval")
async def decide_approval(approval_id: UUID, body: Answer, org: InOrg, run: Run) -> None:
    """In the caller's own name. The first client to decide does so for all of them."""
    await decide(run, org, approval_id, body)


class Link(BaseModel):
    url: str
    name: str


class PortalPicture(BaseModel):
    url: str
    width: int
    height: int


class PortalPictures(BaseModel):
    items: list[PortalPicture]


@router.get(
    "/projects/{project_id}/files/{file_id}/versions/{number}/link", operation_id="openPortalFile"
)
async def open_portal_file(
    project_id: UUID, file_id: UUID, number: int, org: InOrg, run: Run
) -> Link:
    """Only exactly the versions that were shared."""
    await _project(run, org, project_id)
    url, name = await open_shared(run, org.org_id, project_id, file_id, number)
    return Link(url=url, name=name)


@router.get(
    "/projects/{project_id}/files/{file_id}/versions/{number}/pictures",
    operation_id="previewPortalFile",
)
async def preview_portal_file(
    project_id: UUID, file_id: UUID, number: int, org: InOrg, run: Run
) -> PortalPictures:
    await _project(run, org, project_id)
    found = await picture_shared(run, org.org_id, project_id, file_id, number)
    return PortalPictures(items=[PortalPicture(url=url, width=w, height=h) for url, w, h in found])


# --- comments ---------------------------------------------------------------


async def _shown(
    run: Runtime, org: OrgContext, project_id: UUID, about: About, about_id: UUID
) -> None:
    """Refuses what is not shared, as if it did not exist."""
    if about == "project":
        ok = about_id == project_id
    elif about == "task":
        ok = await client_sees(run, org.org_id, project_id, about_id)
    else:
        files = await shared_files(run, org.org_id, project_id)
        ok = about_id in {f.newest.id for f in files}
    if not ok:
        raise not_found()


async def _views(
    run: Runtime, org: OrgContext, found: Sequence[Comment], *, acting: bool
) -> list[PortalComment]:
    named = {i for c in found if c.body for kind, i in mentioned(c.body) if kind == "user"}
    authors = {c.author_id for c in found}
    people, roles = await asyncio.gather(
        names(run, org.org_id, authors | named), roles_of(run, org.org_id, authors)
    )
    return [
        PortalComment(
            id=c.id, author=people.get(c.author_id, ""), author_id=c.author_id,
            by_client=roles.get(c.author_id) == "guest", body=c.body,
            named=[
                PortalNamed(id=i, name=people[i])
                for kind, i in mentioned(c.body or {"type": "doc"})
                if kind == "user" and i in people
            ],
            created_at=c.created_at, edited_at=c.edited_at, version=c.version,
            may_edit=acting and c.body is not None and c.author_id == org.user_id,
        )
        for c in found
    ]  # fmt: skip


@router.get("/projects/{project_id}/comments", operation_id="listPortalComments")
async def list_portal_comments(
    project_id: UUID, org: InOrg, run: Run, task_id: UUID | None = None,
    file_id: UUID | None = None, limit: Limit = 50, cursor: str | None = None,
) -> PortalTalk:  # fmt: skip
    """The newest threads first, about the project unless you say what about. Threads of the team
    among themselves are not here."""
    if task_id and file_id:
        raise Problem(422, "invalid_request", "Send at most one of task_id and file_id")
    project, acting = await _project(run, org, project_id)
    about, about_id = _about(project_id, task_id, file_id)
    await _shown(run, org, project_id, about, about_id)
    before = decode_cursor(cursor, [UUID])[0] if cursor else None
    async with talk(run, org) as tx:
        roots, replies = await comments.threads(
            tx, about, about_id, limit + 1, before, audience="client", project_id=project_id
        )
    page = roots[:limit]
    views, pictures = await asyncio.gather(
        _views(run, org, [*page, *replies], acting=acting and not project.archived),
        pictures_of(run, org.org_id, {c.author_id for c in (*page, *replies)}),
    )
    under: dict[UUID | None, list[PortalComment]] = {}
    for c, v in zip(replies, views[len(page) :], strict=True):
        under.setdefault(c.reply_to, []).append(v)
    return PortalTalk(
        pictures=pictures,
        items=[
            PortalThread(**v.model_dump(), replies=under.get(v.id, [])) for v in views[: len(page)]
        ],
        next_cursor=encode_cursor(page[-1].id) if len(roots) > limit else None,
    )


def _about(project_id: UUID, task_id: UUID | None, file_id: UUID | None) -> tuple[About, UUID]:
    if task_id:
        return "task", task_id
    return ("file", file_id) if file_id else ("project", project_id)


@router.post("/projects/{project_id}/comments", status_code=201, operation_id="addPortalComment")
async def add_portal_comment(
    project_id: UUID, body: PortalSay, org: InOrg, run: Run, repeat: Repeatable
) -> PortalComment:
    await _acting(run, org, project_id)
    root = None
    about, about_id = _about(project_id, body.task_id, body.file_id)
    if body.reply_to:
        root = await _one(run, org, project_id, body.reply_to)
        if root.reply_to:
            raise Problem(422, "invalid_request", "Reply to the comment that began the thread")
        about, about_id = root.about, root.about_id
    await _shown(run, org, project_id, about, about_id)

    async def add() -> PortalComment:
        made = await comments.add(
            tx, project_id=project_id, about=about, about_id=about_id, root=root,
            audience="client", body=body.body, mentioned=(),
        )  # fmt: skip
        return (await _views(run, org, [made], acting=True))[0]

    async with talk(run, org) as tx:
        return await repeat.run(tx, body, PortalComment, add)


async def _one(run: Runtime, org: OrgContext, project_id: UUID, comment_id: UUID) -> Comment:
    async with talk(run, org) as tx:
        found = await comments.find(tx, comment_id)
    if (
        found is None or found.body is None or found.audience != "client"
        or found.project_id != project_id
    ):  # fmt: skip
        raise not_found()
    await _shown(run, org, project_id, found.about, found.about_id)
    return found


async def _own(run: Runtime, org: OrgContext, project_id: UUID, comment_id: UUID) -> None:
    await _acting(run, org, project_id)
    if (await _one(run, org, project_id, comment_id)).author_id != org.user_id:
        raise Problem(403, "not_allowed", "Only the person who wrote a comment can change it")


@router.patch("/projects/{project_id}/comments/{comment_id}", operation_id="changePortalComment")
async def change_portal_comment(
    project_id: UUID, comment_id: UUID, body: PortalChange, org: InOrg, run: Run,
    version: Version, response: Response,
) -> PortalComment:  # fmt: skip
    await _own(run, org, project_id, comment_id)
    try:
        async with talk(run, org) as tx:
            made = await comments.edit(tx, comment_id, version, body.body, ())
    except Stale as e:
        view = (await _views(run, org, [e.current], acting=True))[0]
        raise conflict(view, view.version) from e
    response.headers["ETag"] = etag(made.version)
    return (await _views(run, org, [made], acting=True))[0]


@router.delete(
    "/projects/{project_id}/comments/{comment_id}", status_code=204,
    operation_id="deletePortalComment",
)  # fmt: skip
async def delete_portal_comment(project_id: UUID, comment_id: UUID, org: InOrg, run: Run) -> None:
    await _own(run, org, project_id, comment_id)
    async with talk(run, org) as tx:
        await comments.delete(tx, comment_id)
