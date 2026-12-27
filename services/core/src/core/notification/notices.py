"""The notices of each person. What belongs together becomes one."""

from collections.abc import Collection, Sequence
from datetime import datetime, timedelta
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel

from core.kit import events
from core.kit.db import Tx
from core.notification.choices import Kind, clocks, org_of, ways
from core.notification.happenings import NOTICES_CHANGED, NoticeData
from core.notification.timing import PUSH_MORE, TOGETHER, email_at, push_at

About = Literal["project", "task", "file", "timesheet"]
# How many are kept by name. The rest are only counted
MOST = 20
KEPT = timedelta(days=90)
# From one person at once, such as many tasks in a bulk edit. A comment is read one by one
_TOGETHER_BY_ACTOR: frozenset[Kind] = frozenset(("assigned", "status", "due", "approval", "client"))


class Notice(BaseModel):
    id: UUID
    kind: Kind
    what: str
    project_id: UUID
    about: About
    about_ids: list[UUID]
    count: int
    actor_ids: list[UUID]
    comment_id: UUID | None
    last_at: datetime
    read_at: datetime | None


_COLUMNS = ", ".join(Notice.model_fields)


class News(BaseModel):
    kind: Kind
    what: str = ""
    project_id: UUID
    about: About
    about_id: UUID
    comment_id: UUID | None = None


async def tell(
    tx: Tx,
    people: Collection[UUID],
    news: News,
    *,
    actor: UUID | None,
    at: datetime,
    clients: bool = False,
) -> None:
    """Never of what someone did themself. Check first that all of them may see it. Tell `clients`
    apart from the team."""
    told = sorted(set(people) - {actor})
    if not told:
        return
    how = await ways(tx, told, news.project_id, news.kind, clients=clients)
    when = await clocks(tx, told)
    listed = []
    for person in told:
        if not (how[person].app or how[person].email or how[person].push):
            continue
        if how[person].app:
            listed.append(person)
        values = {
            "org": org_of(tx), "who": person, "kind": news.kind, "what": news.what,
            "p": news.project_id, "about": news.about, "id": news.about_id, "actor": actor,
            "comment": news.comment_id, "at": at,
        }  # fmt: skip
        # A locked row is just being sent, so what comes now begins a new one
        added = await tx.run(
            "UPDATE notification.notice SET"
            "   count = count + CASE WHEN :id = ANY(about_ids) THEN 0 ELSE 1 END,"
            "   about_ids = CASE WHEN :id = ANY(about_ids) OR cardinality(about_ids) >= :most"
            "     THEN about_ids ELSE about_ids || CAST(:id AS uuid) END,"
            "   actor_ids = CASE WHEN CAST(:actor AS uuid) IS NULL"
            "     OR CAST(:actor AS uuid) = ANY(actor_ids) OR cardinality(actor_ids) >= :most"
            "     THEN actor_ids ELSE actor_ids || CAST(:actor AS uuid) END,"
            "   comment_id = coalesce(CAST(:comment AS uuid), comment_id),"
            "   last_at = greatest(last_at, :at),"
            "   push_at = coalesce(push_at, CAST(:push AS timestamptz))"
            " WHERE org_id = :org AND id = (SELECT id FROM notification.notice"
            "   WHERE org_id = :org AND user_id = :who AND read_at IS NULL"
            "     AND first_at > :since AND kind = :kind AND what = :what AND project_id = :p"
            "     AND about = :about AND (:id = ANY(about_ids) OR (:by_actor"
            "       AND actor_ids = array_remove(ARRAY[CAST(:actor AS uuid)], NULL)))"
            "   ORDER BY :id = ANY(about_ids) DESC, first_at DESC LIMIT 1 FOR UPDATE SKIP LOCKED)",
            **values, most=MOST, since=at - TOGETHER, by_actor=news.kind in _TOGETHER_BY_ACTOR,
            push=push_at(at, when[person], PUSH_MORE) if how[person].push else None,
        )  # fmt: skip
        if not added:
            await tx.run(
                "INSERT INTO notification.notice (org_id, user_id, kind, what, project_id, about,"
                "   about_ids, actor_ids, comment_id, first_at, last_at, listed, email_at,"
                "   push_at)"
                " VALUES (:org, :who, :kind, :what, :p, :about, ARRAY[CAST(:id AS uuid)],"
                "   array_remove(ARRAY[CAST(:actor AS uuid)], NULL), CAST(:comment AS uuid), :at,"
                "   :at, :listed, CAST(:email AS timestamptz), CAST(:push AS timestamptz))",
                **values, listed=how[person].app,
                email=email_at(at, when[person]) if how[person].email else None,
                push=push_at(at, when[person]) if how[person].push else None,
            )  # fmt: skip
    await changed(tx, listed)


async def changed(tx: Tx, people: Sequence[UUID]) -> None:
    """Tells their screens to look again."""
    if people:
        org = org_of(tx)
        await events.emit(
            tx, NOTICES_CHANGED, subject=org, key=org,
            data=NoticeData(version=1, people=list(people)),
        )  # fmt: skip


async def projects(tx: Tx, user_id: UUID, *, unread: bool) -> list[UUID]:
    """Those the notices are about. The person may have lost some of them since."""
    rows = await tx.all(
        "SELECT DISTINCT project_id FROM notification.notice"  # noqa: S608
        " WHERE org_id = :org AND user_id = :who AND listed"
        f" {'AND read_at IS NULL' if unread else ''}",
        org=org_of(tx), who=user_id,
    )  # fmt: skip
    return [r.project_id for r in rows]


async def page(
    tx: Tx, user_id: UUID, visible: Collection[UUID], *, unread: bool, limit: int,
    before: tuple[datetime, UUID] | None,
) -> list[Notice]:  # fmt: skip
    values: dict[str, Any] = {}
    if before:
        values["at"], values["id"] = before
    rows = await tx.all(
        f"SELECT {_COLUMNS} FROM notification.notice"  # noqa: S608
        " WHERE org_id = :org AND user_id = :who AND listed AND project_id = ANY(:visible)"
        f" {'AND read_at IS NULL' if unread else ''}"
        f" {'AND (last_at, id) < (:at, CAST(:id AS uuid))' if before else ''}"
        " ORDER BY last_at DESC, id DESC LIMIT :limit",
        org=org_of(tx), who=user_id, visible=list(visible), limit=limit, **values,
    )  # fmt: skip
    return [Notice.model_validate(r, from_attributes=True) for r in rows]


async def unread_count(tx: Tx, user_id: UUID, visible: Collection[UUID], most: int) -> int:
    found: int = await tx.value(
        "SELECT count(*) FROM (SELECT FROM notification.notice"
        "   WHERE org_id = :org AND user_id = :who AND listed AND read_at IS NULL"
        "     AND project_id = ANY(:visible) LIMIT :most) n",
        org=org_of(tx), who=user_id, visible=list(visible), most=most,
    )  # fmt: skip
    return found


async def read(
    tx: Tx, user_id: UUID, *, ids: Sequence[UUID] = (), about_id: UUID | None = None,
    until: datetime | None = None,
) -> None:  # fmt: skip
    """These, those that are about this and nothing else, or all up to a moment. No email or push
    comes any more for what was read."""
    done = await tx.run(
        "UPDATE notification.notice SET read_at = now(), email_at = NULL, push_at = NULL"
        " WHERE org_id = :org AND user_id = :who AND read_at IS NULL AND listed"
        "   AND (id = ANY(:ids) OR (count = 1 AND CAST(:about AS uuid) = ANY(about_ids))"
        "     OR last_at <= CAST(:until AS timestamptz))",
        org=org_of(tx), who=user_id, ids=list(ids), about=about_id, until=until,
    )  # fmt: skip
    if done:
        await changed(tx, [user_id])


Way = Literal["email", "push"]


async def waiting(tx: Tx, user_id: UUID, way: Way) -> list[Notice]:
    """Locked, so nobody else sends the same."""
    rows = await tx.all(
        f"SELECT {_COLUMNS} FROM notification.notice"  # noqa: S608
        f" WHERE org_id = :org AND user_id = :who AND {way}_at <= now()"
        " ORDER BY first_at, id LIMIT 500 FOR UPDATE SKIP LOCKED",
        org=org_of(tx), who=user_id,
    )  # fmt: skip
    return [Notice.model_validate(r, from_attributes=True) for r in rows]


async def send_again(tx: Tx, ids: Sequence[UUID], way: Way, at: datetime | None) -> None:
    """None when it is done with."""
    await tx.run(
        f"UPDATE notification.notice SET {way}_at = CAST(:at AS timestamptz)"  # noqa: S608
        " WHERE org_id = :org AND id = ANY(:ids)",
        org=org_of(tx), ids=list(ids), at=at,
    )  # fmt: skip
