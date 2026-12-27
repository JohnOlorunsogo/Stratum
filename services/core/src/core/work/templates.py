"""Templates of the organization. Each version is kept as it was saved, so neither the projects made
from it nor anybody's plans change when there is a better one."""

import json
from datetime import datetime
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy.exc import IntegrityError

from core.kit import audit
from core.kit.db import Tx
from core.kit.errors import Problem, not_found
from core.work import outline
from core.work.base import Stale, org_of, read
from core.work.outline import Draft, Outline

MOST = 200
MOST_VERSIONS = 100


class TemplateVersion(BaseModel):
    id: UUID
    number: int
    created_by: UUID
    created_at: datetime
    outline: Outline


class Template(BaseModel):
    id: UUID
    name: str
    description: str
    created_by: UUID
    version: int
    newest: TemplateVersion


class TemplateDetail(Template):
    # The newest first
    versions: list[TemplateVersion]


class MadeFrom(BaseModel):
    """The template behind a project."""

    template_id: UUID
    name: str
    number: int
    newest_number: int


_VERSION = (
    "jsonb_build_object('id', v.id, 'number', v.number, 'created_by', v.created_by,"
    " 'created_at', v.created_at, 'outline', v.summary)"
)
# The newest version comes along with each
_TEMPLATE = f"""SELECT t.id, t.name, t.description, t.created_by, t.version,
  (SELECT {_VERSION} FROM work.template_version v
   WHERE v.org_id = t.org_id AND v.template_id = t.id ORDER BY number DESC LIMIT 1) AS newest
  FROM work.template t WHERE t.org_id = :org"""  # noqa: S608


async def every(tx: Tx) -> list[Template]:
    rows = await tx.all(f"{_TEMPLATE} ORDER BY lower(name)", org=org_of(tx))
    return [read(Template, r) for r in rows]


async def get(tx: Tx, template_id: UUID) -> TemplateDetail:
    row = await tx.one(f"{_TEMPLATE} AND t.id = :id", org=org_of(tx), id=template_id)
    if row is None:
        raise not_found()
    versions = await tx.all(
        f"SELECT {_VERSION} AS v FROM work.template_version v"  # noqa: S608
        " WHERE org_id = :org AND template_id = :id ORDER BY number DESC",
        org=org_of(tx), id=template_id,
    )  # fmt: skip
    return TemplateDetail(
        **row._mapping, versions=[TemplateVersion.model_validate(r.v) for r in versions]
    )


async def draft(tx: Tx, version_id: UUID) -> Draft:
    content = await tx.value(
        "SELECT content FROM work.template_version WHERE org_id = :org AND id = :id",
        org=org_of(tx), id=version_id,
    )  # fmt: skip
    if content is None:
        raise Problem(422, "unknown_template", "The organization has no such template")
    return Draft.model_validate(content)


async def behind(tx: Tx, project_id: UUID) -> MadeFrom | None:
    row = await tx.one(
        "SELECT t.id AS template_id, t.name, v.number, (SELECT max(number)"
        "   FROM work.template_version n WHERE n.org_id = t.org_id AND n.template_id = t.id"
        " ) AS newest_number FROM work.project p JOIN work.template_version v"
        "   ON v.org_id = p.org_id AND v.id = p.template_version_id"
        " JOIN work.template t ON t.org_id = v.org_id AND t.id = v.template_id"
        " WHERE p.org_id = :org AND p.id = :p",
        org=org_of(tx), p=project_id,
    )  # fmt: skip
    return read(MadeFrom, row) if row else None


async def add(tx: Tx, name: str, description: str, content: Draft) -> TemplateDetail:
    org = org_of(tx)
    if await tx.value("SELECT count(*) FROM work.template WHERE org_id = :org", org=org) >= MOST:
        raise Problem(422, "too_many_templates", f"An organization has at most {MOST} templates")
    try:
        template_id: UUID = await tx.value(
            "INSERT INTO work.template (org_id, name, description, created_by)"
            " VALUES (:org, :name, :description, :by) RETURNING id",
            org=org, name=name, description=description, by=tx.user_id,
        )  # fmt: skip
    except IntegrityError as e:
        raise _taken(e) or e from e
    await _keep(tx, template_id, 1, content)
    await audit.record(tx, "template.created", target=template_id, kind="template")
    return await get(tx, template_id)


async def add_version(tx: Tx, template_id: UUID, content: Draft) -> TemplateDetail:
    # Two at once get a number each
    if not await tx.value(
        "SELECT true FROM work.template WHERE org_id = :org AND id = :id FOR UPDATE",
        org=org_of(tx), id=template_id,
    ):  # fmt: skip
        raise not_found()
    now = await get(tx, template_id)
    if len(now.versions) >= MOST_VERSIONS:
        raise Problem(422, "too_many_versions", f"A template has at most {MOST_VERSIONS} versions")
    number = now.newest.number + 1
    await _keep(tx, template_id, number, content)
    await audit.record(
        tx, "template.version_saved", target=template_id, kind="template", number=str(number)
    )
    return await get(tx, template_id)


async def _keep(tx: Tx, template_id: UUID, number: int, content: Draft) -> None:
    await tx.run(
        "INSERT INTO work.template_version"
        " (org_id, template_id, number, summary, content, created_by)"
        " VALUES (:org, :id, :number, CAST(:summary AS jsonb), CAST(:content AS jsonb), :by)",
        org=org_of(tx), id=template_id, number=number, by=tx.user_id,
        summary=json.dumps(content.outline().model_dump(mode="json")),
        content=outline.packed(content),
    )  # fmt: skip


async def change(
    tx: Tx, template_id: UUID, version: int, name: str, description: str
) -> TemplateDetail:
    now = await get(tx, template_id)
    if now.version == version and (now.name, now.description) == (name, description):
        return now
    try:
        saved = await tx.run(
            "UPDATE work.template SET name = :name, description = :description,"
            " version = version + 1 WHERE org_id = :org AND id = :id AND version = :version",
            org=org_of(tx), id=template_id, version=version, name=name, description=description,
        )  # fmt: skip
    except IntegrityError as e:
        raise _taken(e) or e from e
    if not saved:
        now = await get(tx, template_id)
        raise Stale(now, now.version)
    await audit.record(tx, "template.changed", target=template_id, kind="template")
    return await get(tx, template_id)


async def remove(tx: Tx, template_id: UUID) -> None:
    """With all its versions. Projects made from it stay as they are."""
    if not await tx.run(
        "DELETE FROM work.template WHERE org_id = :org AND id = :id",
        org=org_of(tx), id=template_id,
    ):  # fmt: skip
        raise not_found()
    await audit.record(tx, "template.removed", target=template_id, kind="template")


def _taken(e: IntegrityError) -> Problem | None:
    if "template_name" in str(e.orig):
        return Problem(409, "name_taken", "Another template has this name")
    return None
