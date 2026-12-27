"""Comments in threads of one level, with everything they said before."""

import json
from collections.abc import Collection, Sequence
from datetime import datetime
from typing import Any
from uuid import UUID, uuid7

from pydantic import BaseModel

from core.collaboration.base import About, Audience, org_of
from core.collaboration.happenings import (
    COMMENT_ADDED,
    COMMENT_CHANGED,
    COMMENT_DELETED,
    CommentData,
)
from core.kit import audit, events
from core.kit.db import Tx
from core.kit.errors import Problem, not_found
from core.kit.events import EventType

# More than anyone reads, and each is loaded with its thread
MOST_REPLIES = 500


class Comment(BaseModel):
    id: UUID
    project_id: UUID
    about: About
    about_id: UUID
    reply_to: UUID | None
    audience: Audience
    # Null once deleted
    body: dict[str, Any] | None
    author_id: UUID
    created_at: datetime
    edited_at: datetime | None
    version: int


class Stale(Exception):
    """Someone changed the comment first, in another window."""

    def __init__(self, current: Comment) -> None:
        self.current = current


class Earlier(BaseModel):
    """What a comment said before an edit."""

    version: int
    body: dict[str, Any]
    written_at: datetime


_COLUMNS = ", ".join(Comment.model_fields)


def _read(row: Any) -> Comment:
    return Comment.model_validate(row, from_attributes=True)


async def find(tx: Tx, comment_id: UUID, *, lock: bool = False) -> Comment | None:
    row = await tx.one(
        f"SELECT {_COLUMNS} FROM collaboration.comment"  # noqa: S608
        f" WHERE org_id = :org AND id = :id {'FOR NO KEY UPDATE' if lock else ''}",
        org=org_of(tx), id=comment_id,
    )  # fmt: skip
    return _read(row) if row else None


async def threads(
    tx: Tx,
    about: About,
    about_id: UUID,
    limit: int,
    before: UUID | None,
    *,
    audience: Audience | None = None,
    project_id: UUID | None = None,
) -> tuple[list[Comment], list[Comment]]:
    """The newest threads first, and all their replies, the oldest first. One that was deleted
    counts only while someone's reply still hangs on it. Clients say which project they are in: what
    was said to those of another is none of their business, also in the moment after a move."""
    roots = await tx.all(
        f"SELECT {_COLUMNS} FROM collaboration.comment c"  # noqa: S608
        " WHERE org_id = :org AND about = :about AND about_id = :id AND reply_to IS NULL"
        "   AND (CAST(:before AS uuid) IS NULL OR id < :before)"
        "   AND (CAST(:audience AS text) IS NULL OR audience = :audience)"
        "   AND (CAST(:p AS uuid) IS NULL OR project_id = :p)"
        "   AND (deleted_at IS NULL OR EXISTS (SELECT FROM collaboration.comment r"
        "     WHERE r.org_id = c.org_id AND r.reply_to = c.id AND r.deleted_at IS NULL))"
        " ORDER BY id DESC LIMIT :limit",
        org=org_of(tx), about=about, id=about_id, before=before, limit=limit,
        audience=audience, p=project_id,
    )  # fmt: skip
    replies = await tx.all(
        f"SELECT {_COLUMNS} FROM collaboration.comment"  # noqa: S608
        " WHERE org_id = :org AND reply_to = ANY(:roots) AND deleted_at IS NULL ORDER BY id",
        org=org_of(tx), roots=[r.id for r in roots],
    )  # fmt: skip
    return [_read(r) for r in roots], [_read(r) for r in replies]


async def matching(
    tx: Tx, q: str, projects: Collection[UUID], before: UUID | None, limit: int
) -> list[Comment]:
    """Comments with these words, the newest first. Ask only about projects the person may see."""
    rows = await tx.all(
        f"SELECT {_COLUMNS} FROM collaboration.comment"  # noqa: S608
        " WHERE org_id = :org AND project_id = ANY(:projects) AND deleted_at IS NULL"
        "   AND words @@ (SELECT kit.sought(:q))"
        "   AND (CAST(:before AS uuid) IS NULL OR id < :before) ORDER BY id DESC LIMIT :limit",
        org=org_of(tx), projects=list(projects), q=q, before=before, limit=limit,
    )  # fmt: skip
    return [_read(r) for r in rows]


async def _tell(
    tx: Tx, kind: EventType[CommentData], c: Comment, mentioned: Collection[UUID] = ()
) -> None:
    await events.emit(
        tx, kind, subject=c.id, key=c.project_id,
        data=CommentData(
            version=c.version, about=c.about, about_id=c.about_id, thread=c.reply_to or c.id,
            audience=c.audience, mentioned=sorted(mentioned),
        ),
    )  # fmt: skip


async def add(
    tx: Tx, *, project_id: UUID, about: About, about_id: UUID, root: Comment | None,
    audience: Audience, body: dict[str, Any], mentioned: Collection[UUID],
) -> Comment:  # fmt: skip
    if root:
        # Waits for a deletion of the thread, and then sees it
        now = await find(tx, root.id, lock=True)
        if now is None or now.body is None:
            raise Problem(409, "comment_deleted", "The comment you reply to was deleted")
        if (
            await tx.value(
                "SELECT count(*) FROM collaboration.comment WHERE org_id = :org AND reply_to = :id",
                org=org_of(tx), id=root.id,
            )
            >= MOST_REPLIES
        ):  # fmt: skip
            raise Problem(409, "thread_full", f"A thread holds at most {MOST_REPLIES} replies")
    row = await tx.one(
        "INSERT INTO collaboration.comment (org_id, id, project_id, about, about_id, reply_to,"  # noqa: S608
        "   audience, body, author_id)"
        " VALUES (:org, :id, :p, :about, :about_id, :root, :audience, CAST(:body AS jsonb), :me)"
        f" RETURNING {_COLUMNS}",
        org=org_of(tx), id=uuid7(), p=project_id, about=about, about_id=about_id,
        root=root.id if root else None, audience=audience, body=json.dumps(body), me=tx.user_id,
    )  # fmt: skip
    made = _read(row)
    await _tell(tx, COMMENT_ADDED, made, mentioned)
    return made


async def edit(
    tx: Tx, comment_id: UUID, version: int, body: dict[str, Any], mentioned: Collection[UUID]
) -> Comment:
    """`mentioned` holds only those who were not named in it before."""
    was = await find(tx, comment_id, lock=True)
    if was is None or was.body is None:
        raise not_found()
    if was.version != version:
        raise Stale(was)
    if was.body == body:
        return was
    await tx.run(
        "INSERT INTO collaboration.comment_version (org_id, comment_id, version, body, written_at)"
        " VALUES (:org, :id, :version, CAST(:body AS jsonb), :at)",
        org=org_of(tx), id=comment_id, version=was.version, body=json.dumps(was.body),
        at=was.edited_at or was.created_at,
    )  # fmt: skip
    row = await tx.one(
        "UPDATE collaboration.comment SET body = CAST(:body AS jsonb), edited_at = now(),"  # noqa: S608
        "   version = version + 1 WHERE org_id = :org AND id = :id"
        f" RETURNING {_COLUMNS}",
        org=org_of(tx), id=comment_id, body=json.dumps(body),
    )  # fmt: skip
    made = _read(row)
    await _tell(tx, COMMENT_CHANGED, made, mentioned)
    return made


async def delete(tx: Tx, comment_id: UUID) -> None:
    """The words go, also those from before each edit. That someone spoke here stays."""
    was = await find(tx, comment_id, lock=True)
    if was is None or was.body is None:
        raise not_found()
    await tx.run(
        "DELETE FROM collaboration.comment_version WHERE org_id = :org AND comment_id = :id",
        org=org_of(tx), id=comment_id,
    )  # fmt: skip
    row = await tx.one(
        "UPDATE collaboration.comment SET body = NULL, deleted_at = now(), version = version + 1"  # noqa: S608
        f" WHERE org_id = :org AND id = :id RETURNING {_COLUMNS}",
        org=org_of(tx), id=comment_id,
    )  # fmt: skip
    if was.author_id != tx.user_id:
        await audit.record(
            tx, "comment.removed", target=comment_id, kind="comment",
            project=str(was.project_id), person=str(was.author_id),
        )  # fmt: skip
    await _tell(tx, COMMENT_DELETED, _read(row))


async def earlier(tx: Tx, comment_id: UUID) -> list[Earlier]:
    rows = await tx.all(
        "SELECT version, body, written_at FROM collaboration.comment_version"
        " WHERE org_id = :org AND comment_id = :id ORDER BY version DESC LIMIT 100",
        org=org_of(tx), id=comment_id,
    )  # fmt: skip
    return [Earlier.model_validate(r, from_attributes=True) for r in rows]


async def speakers(tx: Tx, thread: UUID) -> set[UUID]:
    rows = await tx.all(
        "SELECT DISTINCT author_id FROM collaboration.comment WHERE org_id = :org"
        " AND (id = :thread OR reply_to = :thread) AND deleted_at IS NULL",
        org=org_of(tx), thread=thread,
    )  # fmt: skip
    return {r.author_id for r in rows}


async def purge(tx: Tx, about: About, about_id: UUID) -> None:
    """All that was said about something that is gone for good. For a project, all that was said
    anywhere in it."""
    where = "project_id = :id" if about == "project" else "about = :about AND about_id = :id"
    await tx.run(
        f"DELETE FROM collaboration.comment WHERE org_id = :org AND {where}",  # noqa: S608
        org=org_of(tx), id=about_id, **({} if about == "project" else {"about": about}),
    )  # fmt: skip


async def move(tx: Tx, about: About, ids: Sequence[UUID], project_id: UUID) -> None:
    """Comments go along with a task to its new project. Other clients are there, or none, so what
    was shared turns internal. A thread changes in one statement, because replies must agree."""
    await tx.run(
        "UPDATE collaboration.comment SET project_id = :p, audience = 'internal'"
        " WHERE org_id = :org AND about = :about AND about_id = ANY(:ids) AND project_id <> :p",
        org=org_of(tx), about=about, ids=list(ids), p=project_id,
    )  # fmt: skip
