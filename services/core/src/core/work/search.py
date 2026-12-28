"""Projects and tasks by the words in them."""

import re
from collections.abc import Collection
from uuid import UUID

from pydantic import BaseModel

from core.kit.db import Tx
from core.kit.rich_text import plain
from core.kit.search import excerpt
from core.work.base import org_of
from core.work.projects import MAY_SEE, Status

# As people write it: WEB-12
_NUMBERED = re.compile(r"\s*([A-Za-z0-9]{1,10})-(\d{1,9})\s*")

type Place = tuple[bool, UUID]


class FoundProject(BaseModel):
    id: UUID
    code: str
    name: str
    archived: bool
    # Where the words are, when they are not all in its name
    excerpt: str | None


class FoundTask(BaseModel):
    id: UUID
    project_id: UUID
    project_code: str
    project_name: str
    number: int
    title: str
    status: Status
    excerpt: str | None


async def projects(
    tx: Tx, q: str, *, teams: Collection[UUID], open_too: bool, after: Place | None, limit: int
) -> list[tuple[Place, FoundProject]]:
    """Found by name first, then by description, the newest first. Ask the permission engine before
    showing any."""
    rows = await tx.all(
        "SELECT * FROM (SELECT p.id, p.code, p.name, p.archived_at IS NOT NULL AS archived,"  # noqa: S608
        "   p.description, ts_filter(p.words, '{a}') @@ (SELECT kit.sought(:q)) AS named"
        "  FROM work.project p WHERE p.org_id = :org AND p.deleted_at IS NULL"
        f"   AND p.words @@ (SELECT kit.sought(:q)) AND {MAY_SEE}) f"
        " WHERE CAST(:id AS uuid) IS NULL OR (named, id) < (:named, CAST(:id AS uuid))"
        " ORDER BY named DESC, id DESC LIMIT :limit",
        org=org_of(tx), q=q, person=tx.user_id, teams=list(teams), open=open_too, limit=limit,
        named=after[0] if after else False, id=after[1] if after else None,
    )  # fmt: skip
    return [
        (
            (r.named, r.id),
            FoundProject(
                id=r.id, code=r.code, name=r.name, archived=r.archived,
                excerpt=None if r.named else excerpt(r.description, q),
            ),
        )
        for r in rows
    ]  # fmt: skip


async def tasks(
    tx: Tx, q: str, *, teams: Collection[UUID], open_too: bool, after: Place | None, limit: int
) -> list[tuple[Place, FoundTask]]:
    """Found by title or number first, then by description, the newest first. Ask the permission
    engine before showing any."""
    numbered = _NUMBERED.fullmatch(q)
    # Nobody can tell the database how many tasks have a word. Joined to the projects, it expects a
    # few and compares each task with each project. So the projects are a list here, joined last
    rows = await tx.all(
        "WITH places AS MATERIALIZED (SELECT p.id, p.code, p.name FROM work.project p"  # noqa: S608
        f"   WHERE p.org_id = :org AND p.deleted_at IS NULL AND {MAY_SEE}),"
        " sought AS MATERIALIZED (SELECT kit.sought(:q) AS q),"
        " found AS MATERIALIZED (SELECT t.id, t.project_id,"
        "    ts_filter(t.words, '{a}') @@ (SELECT q FROM sought)"
        "      OR coalesce(t.number = :number, false) AS named"
        "   FROM work.task t WHERE t.org_id = :org AND t.deleted_at IS NULL"
        "     AND t.project_id = ANY(ARRAY(SELECT id FROM places))"
        "     AND (t.words @@ (SELECT q FROM sought)"
        "       OR (t.number = CAST(:number AS integer)"
        "         AND t.project_id = ANY(ARRAY("
        "           SELECT id FROM places WHERE code = upper(:code)))))),"
        " next AS MATERIALIZED (SELECT * FROM found"
        "   WHERE CAST(:id AS uuid) IS NULL OR (named, id) < (:named, CAST(:id AS uuid))"
        "   ORDER BY named DESC, id DESC LIMIT :limit)"
        " SELECT t.id, t.project_id, p.code, p.name, n.named, t.number, t.title, t.description,"
        "   jsonb_build_object('id', w.id, 'name', w.name, 'category', w.category) AS status"
        " FROM next n JOIN places p ON p.id = n.project_id"
        " JOIN work.task t ON t.org_id = :org AND t.id = n.id"
        " JOIN work.workflow_status w ON w.org_id = :org AND w.id = t.status_id"
        " ORDER BY n.named DESC, t.id DESC",
        org=org_of(tx), q=q, person=tx.user_id, teams=list(teams), open=open_too, limit=limit,
        code=numbered[1] if numbered else "", number=int(numbered[2]) if numbered else None,
        named=after[0] if after else False, id=after[1] if after else None,
    )  # fmt: skip
    return [
        (
            (r.named, r.id),
            FoundTask(
                id=r.id, project_id=r.project_id, project_code=r.code, project_name=r.name,
                number=r.number, title=r.title, status=r.status,
                excerpt=None if r.named else excerpt(plain(r.description), q),
            ),
        )
        for r in rows
    ]  # fmt: skip
