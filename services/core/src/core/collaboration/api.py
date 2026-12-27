"""Comments on projects and tasks, and the activity of a project.

All of it is internal: a client reads the threads meant for them through the portal, never here."""

import asyncio
from collections.abc import Collection, Iterable, Sequence
from datetime import datetime
from typing import Annotated, Literal, Self
from uuid import UUID

from fastapi import APIRouter, Query, Response
from pydantic import BaseModel, model_validator

from core.collaboration import activity, approvals_api, comments, portal_api
from core.collaboration.activity import Happening, Topic
from core.collaboration.base import About, Audience, Repeatable, Version, talk
from core.collaboration.comments import Comment, Earlier, Stale
from core.file.public import file_facts
from core.identity.public import InOrg, OrgContext, names, roles_of, team_names, team_people
from core.kit.api import Body, Limit, Page, conflict, decode_cursor, encode_cursor, etag
from core.kit.errors import Problem, not_found
from core.kit.rich_text import Message, mentioned, plain
from core.kit.runtime import Run, Runtime
from core.kit.search import Sought, beginning, excerpt
from core.work.public import project_facts, projects_of, task_facts

router = APIRouter(prefix="/v1/orgs/{org_id}", tags=["collaboration"])
router.include_router(approvals_api.router)
router.include_router(portal_api.router)

# A comment is not a mailing list
MOST_MENTIONS = 50


class NewComment(Body):
    """About a task or a file, or about a project as a whole. A reply goes where its thread is."""

    task_id: UUID | None = None
    file_id: UUID | None = None
    project_id: UUID | None = None
    reply_to: UUID | None = None
    audience: Audience = "internal"
    body: Message

    @model_validator(mode="after")
    def _one_place(self) -> Self:
        places = (self.task_id, self.file_id, self.project_id, self.reply_to)
        if sum(x is not None for x in places) != 1:
            raise ValueError("send one of task_id, file_id, project_id and reply_to")
        if self.reply_to and "audience" in self.model_fields_set:
            raise ValueError("a reply has the audience of its thread")
        return self


class CommentChange(Body):
    body: Message


class Named(BaseModel):
    kind: Literal["user", "team"]
    id: UUID
    name: str


class CommentView(Comment):
    author: str
    # Everyone named in it, with their names now
    named: list[Named]
    may_edit: bool
    may_delete: bool


class CommentMade(BaseModel):
    comment: CommentView
    # Named in it, but without access. They were not told
    cannot_see: list[Named]


class Thread(CommentView):
    replies: list[CommentView]


class EarlierView(Earlier):
    named: list[Named]


class CommentHistory(BaseModel):
    items: list[EarlierView]


class HappeningView(Happening):
    # Null for what the system did by itself
    actor: str | None
    # Of the task or file. Null when it is gone from the project
    title: str | None
    number: int | None


class FoundComment(BaseModel):
    id: UUID
    project_id: UUID
    project_code: str
    project_name: str
    about: About
    about_id: UUID
    # Of the task or file
    title: str | None
    number: int | None
    author: str
    created_at: datetime
    # The part with the words in it
    excerpt: str


class RecentView(HappeningView):
    project_code: str
    project_name: str


def _asked(
    task_id: UUID | None, file_id: UUID | None, project_id: UUID | None
) -> list[tuple[About, UUID]]:
    places: tuple[tuple[About, UUID | None], ...] = (
        ("task", task_id), ("file", file_id), ("project", project_id),
    )  # fmt: skip
    return [(about, i) for about, i in places if i]


async def _place(
    run: Runtime, org: OrgContext, about: About, about_id: UUID, action: str
) -> UUID:  # fmt: skip
    """The project of what a comment is about, if the person may do this there. Changes need it to
    be open."""
    project_id = about_id
    if about == "task":
        task = (await task_facts(run, org.org_id, [about_id])).get(about_id)
        if task is None:
            raise not_found()
        project_id = task.project_id
    elif about == "file":
        file = (await file_facts(run, org.org_id, [about_id])).get(about_id)
        if file is None:
            raise not_found()
        project_id = file.project_id
    obj = f"project:{project_id}"
    if action == "can_view_internal":
        await run.authz.require_read(org.user_id, action, obj)
    else:
        await run.authz.require_change(org.user_id, action, obj, visible="can_view_internal")
    project = (await project_facts(run, org.org_id, [project_id])).get(project_id)
    if project is None:
        raise not_found()
    if project.archived and action != "can_view_internal":
        raise Problem(409, "project_archived", "This project is archived, so it cannot be changed")
    return project_id


async def _named(
    run: Runtime, org: OrgContext, bodies: Iterable[dict[str, object] | None]
) -> dict[tuple[str, UUID], Named]:
    keys = {key for body in bodies if body for key in mentioned(body)}
    people, teams = await asyncio.gather(
        names(run, org.org_id, {i for kind, i in keys if kind == "user"}),
        team_names(run, org.org_id, {i for kind, i in keys if kind == "team"}),
    )
    return {("user", i): Named(kind="user", id=i, name=n) for i, n in people.items()} | {
        ("team", i): Named(kind="team", id=i, name=n) for i, n in teams.items()
    }


async def _views(
    run: Runtime, org: OrgContext, project_id: UUID, found: Sequence[Comment]
) -> list[CommentView]:
    obj = f"project:{project_id}"
    people, named, speaks, moderates, projects = await asyncio.gather(
        names(run, org.org_id, {c.author_id for c in found}),
        _named(run, org, (c.body for c in found)),
        run.authz.allowed(org.user_id, "can_comment_internal", obj, change=False),
        run.authz.allowed(org.user_id, "can_edit_any_task", obj, change=False),
        project_facts(run, org.org_id, [project_id]),
    )
    is_open = project_id in projects and not projects[project_id].archived
    out = []
    for c in found:
        live = is_open and c.body is not None
        mine = live and speaks and c.author_id == org.user_id
        out.append(
            CommentView(
                **c.model_dump(), author=people.get(c.author_id, ""),
                named=[named[k] for k in mentioned(c.body or {"type": "doc"}) if k in named],
                may_edit=mine, may_delete=mine or (live and moderates),
            )
        )  # fmt: skip
    return out


async def _reach(
    run: Runtime, org: OrgContext, project_id: UUID, audience: Audience,
    keys: Collection[tuple[str, UUID]],
) -> tuple[set[UUID], list[Named]]:  # fmt: skip
    """Who of those named may read the comment, and who may not. Nobody gains access by it."""
    if len(keys) > MOST_MENTIONS:
        raise Problem(
            422, "too_many_mentions", f"Name at most {MOST_MENTIONS} people and teams at once"
        )
    users = {i for kind, i in keys if kind == "user"}
    team_ids = {i for kind, i in keys if kind == "team"}
    here, called, in_teams = await asyncio.gather(
        roles_of(run, org.org_id, users),
        team_names(run, org.org_id, team_ids),
        team_people(run, org.org_id, team_ids),
    )
    if users - here.keys() or team_ids - called.keys():
        raise Problem(422, "unknown_person", "Someone you named is not in this organization")
    everyone = sorted(users.union(*in_teams.values()))
    action = "can_view" if audience == "client" else "can_view_internal"
    answers = await asyncio.gather(
        *(run.authz.allowed(u, action, f"project:{project_id}", change=False) for u in everyone)
    )
    may = {u for u, yes in zip(everyone, answers, strict=True) if yes}
    people = await names(run, org.org_id, users - may)
    lacking = [Named(kind="user", id=u, name=people.get(u, "")) for u in sorted(users - may)]
    lacking += [
        Named(kind="team", id=t, name=called[t])
        for t in sorted(team_ids)
        if in_teams.get(t, set()) - may
    ]
    return may, lacking


async def _one(run: Runtime, org: OrgContext, comment_id: UUID, action: str) -> Comment:
    """A comment that still says something, on something the person may see."""
    async with talk(run, org) as tx:
        found = await comments.find(tx, comment_id)
    if found is None or found.body is None:
        raise not_found()
    project_id = await _place(run, org, found.about, found.about_id, action)
    return found.model_copy(update={"project_id": project_id})


@router.get("/comments", operation_id="listComments")
async def list_comments(
    org: InOrg, run: Run, task_id: UUID | None = None, file_id: UUID | None = None,
    project_id: UUID | None = None, limit: Limit = 50, cursor: str | None = None,
) -> Page[Thread]:  # fmt: skip
    """The newest threads first. Ask for one task or file, or for a project as a whole."""
    asked = _asked(task_id, file_id, project_id)
    if len(asked) != 1:
        raise Problem(422, "invalid_request", "Send one of task_id, file_id and project_id")
    about, about_id = asked[0]
    before = decode_cursor(cursor, [UUID])[0] if cursor else None
    place = await _place(run, org, about, about_id, "can_view_internal")
    async with talk(run, org) as tx:
        roots, replies = await comments.threads(tx, about, about_id, limit + 1, before)
    more, roots = len(roots) > limit, roots[:limit]
    kept = {r.id for r in roots}
    replies = [r for r in replies if r.reply_to in kept]
    views = await _views(run, org, place, [*roots, *replies])
    return Page(
        items=[
            Thread(**v.model_dump(), replies=[r for r in views[len(roots) :] if r.reply_to == v.id])
            for v in views[: len(roots)]
        ],
        next_cursor=encode_cursor(roots[-1].id) if more else None,
    )


@router.post("/comments", status_code=201, operation_id="addComment")
async def add_comment(body: NewComment, org: InOrg, run: Run, repeat: Repeatable) -> CommentMade:
    root = None
    if body.reply_to:
        root = await _one(run, org, body.reply_to, "can_comment_internal")
        if root.reply_to:
            raise Problem(422, "invalid_request", "Reply to the comment that began the thread")
        about, about_id, audience = root.about, root.about_id, root.audience
        project_id = root.project_id
    else:
        about, about_id = _asked(body.task_id, body.file_id, body.project_id)[0]
        audience = body.audience
        project_id = await _place(run, org, about, about_id, "can_comment_internal")
    may, lacking = await _reach(run, org, project_id, audience, mentioned(body.body))

    async def add() -> CommentMade:
        made = await comments.add(
            tx, project_id=project_id, about=about, about_id=about_id, root=root,
            audience=audience, body=body.body, mentioned=may - {org.user_id},
        )  # fmt: skip
        return CommentMade(
            comment=(await _views(run, org, project_id, [made]))[0], cannot_see=lacking
        )

    async with talk(run, org) as tx:
        return await repeat.run(tx, body, CommentMade, add)


@router.patch("/comments/{comment_id}", operation_id="changeComment")
async def change_comment(
    comment_id: UUID, body: CommentChange, org: InOrg, run: Run, version: Version,
    response: Response,
) -> CommentMade:  # fmt: skip
    """Only by who wrote it. What it said before stays readable."""
    was = await _one(run, org, comment_id, "can_comment_internal")
    if was.author_id != org.user_id:
        raise Problem(403, "not_allowed", "Only the person who wrote a comment can change it")
    keys = mentioned(body.body)
    may, lacking = await _reach(run, org, was.project_id, was.audience, keys)
    # Naming someone again in an edit does not call them a second time
    old, _ = await _reach(run, org, was.project_id, was.audience, _still(was, keys))
    try:
        async with talk(run, org) as tx:
            made = await comments.edit(tx, comment_id, version, body.body, may - old)
    except Stale as e:
        view = (await _views(run, org, was.project_id, [e.current]))[0]
        raise conflict(view, view.version) from e
    response.headers["ETag"] = etag(made.version)
    return CommentMade(
        comment=(await _views(run, org, was.project_id, [made]))[0], cannot_see=lacking
    )


def _still(was: Comment, keys: Collection[tuple[str, UUID]]) -> list[tuple[str, UUID]]:
    """Named before and now. Whoever left since is not asked about."""
    return [k for k in mentioned(was.body or {"type": "doc"}) if k in keys]


@router.delete("/comments/{comment_id}", status_code=204, operation_id="deleteComment")
async def delete_comment(comment_id: UUID, org: InOrg, run: Run) -> None:
    """By who wrote it, and by those who lead or manage the project."""
    was = await _one(run, org, comment_id, "can_comment_internal")
    if was.author_id != org.user_id and not await run.authz.allowed(
        org.user_id, "can_edit_any_task", f"project:{was.project_id}", change=True
    ):
        raise Problem(403, "not_allowed", "Only its writer, a lead or a manager can delete this")
    async with talk(run, org) as tx:
        await comments.delete(tx, comment_id)


@router.get("/comments/{comment_id}/versions", operation_id="listCommentVersions")
async def list_comment_versions(comment_id: UUID, org: InOrg, run: Run) -> CommentHistory:
    """What it said before each edit, the newest first."""
    await _one(run, org, comment_id, "can_view_internal")
    async with talk(run, org) as tx:
        found = await comments.earlier(tx, comment_id)
    named = await _named(run, org, (e.body for e in found))
    return CommentHistory(
        items=[
            EarlierView(**e.model_dump(), named=[named[k] for k in mentioned(e.body) if k in named])
            for e in found
        ]
    )


async def activity_views(
    run: Runtime, org: OrgContext, found: Sequence[Happening]
) -> list[HappeningView]:
    people, tasks, files = await asyncio.gather(
        names(run, org.org_id, {h.actor_id for h in found if h.actor_id}),
        task_facts(run, org.org_id, {h.about_id for h in found if h.about == "task"}),
        file_facts(run, org.org_id, {h.about_id for h in found if h.about == "file"}),
    )
    out = []
    for h in found:
        task = tasks.get(h.about_id) if h.about == "task" else None
        if task and task.project_id != h.project_id:
            # It moved to a project this person may not know of
            task = None
        file = files.get(h.about_id) if h.about == "file" else None
        if file and file.project_id != h.project_id:
            file = None
        out.append(
            HappeningView(
                **h.model_dump(), actor=people.get(h.actor_id, "") if h.actor_id else None,
                title=task.title if task else file.name if file else None,
                number=task.number if task else None,
            )
        )  # fmt: skip
    return out


@router.get("/projects/{project_id}/activity", operation_id="listActivity")
async def list_activity(
    project_id: UUID, org: InOrg, run: Run, user_id: UUID | None = None,
    topic: Annotated[Topic | None, Query()] = None, limit: Limit = 50, cursor: str | None = None,
) -> Page[HappeningView]:  # fmt: skip
    """What happened here, the newest first, by one person or of one kind."""
    await _place(run, org, "project", project_id, "can_view_internal")
    before = decode_cursor(cursor, [datetime.fromisoformat, UUID]) if cursor else None
    async with talk(run, org) as tx:
        found = await activity.of_project(
            tx, project_id, person=user_id, topic=topic, limit=limit + 1,
            before=(before[0], before[1]) if before else None,
        )  # fmt: skip
    page = found[:limit]
    return Page(
        items=await activity_views(run, org, page),
        next_cursor=encode_cursor(page[-1].at, page[-1].id) if len(found) > limit else None,
    )


@router.get("/recent-activity", operation_id="listRecentActivity")
async def list_recent_activity(
    org: InOrg, run: Run, limit: Annotated[int, Query(ge=1, le=50)] = 10
) -> Page[RecentView]:
    """The newest that happened in all projects the caller is on."""
    mine = await projects_of(run, org, mine=True)
    async with talk(run, org) as tx:
        found = await activity.newest(tx, sorted(mine), limit)
    views, places = await asyncio.gather(
        activity_views(run, org, found),
        project_facts(run, org.org_id, {h.project_id for h in found}),
    )
    items = [
        RecentView(**v.model_dump(), project_code=p.code, project_name=p.name)
        for v in views
        if (p := places.get(v.project_id))
    ]
    return Page(items=items, next_cursor=None)


@router.get("/search/comments", operation_id="searchComments")
async def search_comments(
    q: Sought, org: InOrg, run: Run, limit: Limit = 20, cursor: str | None = None
) -> Page[FoundComment]:
    """The newest first. Not those on what was deleted."""
    before: UUID | None = decode_cursor(cursor, [UUID])[0] if cursor else None
    seen = await projects_of(run, org)
    shown: list[FoundComment] = []
    while seen:
        async with talk(run, org) as tx:
            found = await comments.matching(tx, q, seen, before, limit + 1)
        shown += await _found(run, org, q, found)
        if len(found) <= limit or len(shown) > limit:
            break
        before = found[-1].id
    page = shown[:limit]
    return Page(items=page, next_cursor=encode_cursor(page[-1].id) if len(shown) > limit else None)


async def _found(
    run: Runtime, org: OrgContext, q: str, found: Sequence[Comment]
) -> list[FoundComment]:
    projects, tasks, files, people = await asyncio.gather(
        project_facts(run, org.org_id, {c.project_id for c in found}),
        task_facts(run, org.org_id, {c.about_id for c in found if c.about == "task"}),
        file_facts(run, org.org_id, {c.about_id for c in found if c.about == "file"}),
        names(run, org.org_id, {c.author_id for c in found}),
    )
    out = []
    for c in found:
        project = projects.get(c.project_id)
        task, file = tasks.get(c.about_id), files.get(c.about_id)
        thing = task or file
        # Deleted, or just moved to a project this person may not know of
        if project is None or (c.about != "project" and thing is None):
            continue
        if thing and thing.project_id != c.project_id:
            continue
        said = plain(c.body)
        out.append(
            FoundComment(
                id=c.id, project_id=c.project_id, project_code=project.code,
                project_name=project.name, about=c.about, about_id=c.about_id,
                title=task.title if task else file.name if file else None,
                number=task.number if task else None, author=people.get(c.author_id, ""),
                created_at=c.created_at, excerpt=excerpt(said, q) or beginning(said),
            )
        )  # fmt: skip
    return out
