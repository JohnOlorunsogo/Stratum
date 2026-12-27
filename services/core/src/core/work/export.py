"""One project as files that other programs can open: JSON for all of it, CSV for its tasks and
their history."""

import asyncio
import json
import zipfile
from collections.abc import AsyncIterator, Mapping, Sequence
from tempfile import SpooledTemporaryFile
from typing import IO, Any
from uuid import UUID

from core.kit import money, sheets
from core.kit.db import Tx
from core.kit.errors import not_found
from core.work import members, projects
from core.work.base import org_of
from core.work.fields import CustomField
from core.work.rich_text import plain

PAGE = 1000
IN_MEMORY = 10_000_000

TASK_HEAD = (
    "number", "title", "status", "category", "priority", "owner", "contributors", "labels",
    "start", "due", "estimate_hours", "parent", "description", "created", "created_by",
    "completed", "id", "milestone", "waits_for",
)  # fmt: skip
HISTORY_HEAD = ("time_utc", "person", "task", "field", "before", "after")
PRIORITIES = ("critical", "high", "normal", "low")


async def people_in(tx: Tx, project_id: UUID) -> set[UUID]:
    """Everyone the export names."""
    rows = await tx.all(
        "SELECT owner_id AS id FROM work.task WHERE org_id = :org AND project_id = :p"
        " UNION SELECT created_by FROM work.task WHERE org_id = :org AND project_id = :p"
        " UNION SELECT user_id FROM work.task_contributor WHERE org_id = :org AND project_id = :p"
        " UNION SELECT actor_id FROM work.change WHERE org_id = :org AND project_id = :p"
        " UNION SELECT author_id FROM work.project_update WHERE org_id = :org AND project_id = :p"
        " UNION SELECT principal_id FROM work.project_member"
        "   WHERE org_id = :org AND project_id = :p AND principal_kind = 'user'"
        " UNION SELECT CAST(t.custom ->> CAST(f.id AS text) AS uuid) FROM work.custom_field f"
        "   JOIN work.task t ON t.org_id = f.org_id AND t.project_id = f.project_id"
        "   WHERE f.org_id = :org AND f.project_id = :p AND f.kind = 'person'"
        " UNION SELECT CAST(v ->> 'value' AS uuid) FROM work.change c"
        "   CROSS JOIN LATERAL (VALUES (c.before), (c.after)) x(v)"
        "   WHERE c.org_id = :org AND c.project_id = :p AND c.field = 'custom'"
        "     AND v -> 'field' ->> 'kind' = 'person'",
        org=org_of(tx), p=project_id,
    )  # fmt: skip
    return {r.id for r in rows if r.id}


async def write(tx: Tx, project_id: UUID, names: Mapping[UUID, str]) -> IO[bytes]:
    """`names` has the teams too. The caller closes the file. Tasks in the trash stay out."""
    project = await projects.get(tx, project_id)
    if project is None:
        raise not_found()
    out = SpooledTemporaryFile(IN_MEMORY)  # noqa: SIM115
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        head = project.model_dump(mode="json") | {
            "members": [
                {"kind": m.principal_kind, "id": str(m.principal_id), "role": m.role,
                 "name": names.get(m.principal_id)}
                for m in await members.rows(tx, project_id)
            ],
            "updates": [
                dict(r._mapping)
                for r in await tx.all(
                    "SELECT at, health, reason, author_id FROM work.project_update"
                    " WHERE org_id = :org AND project_id = :p ORDER BY at, id",
                    org=org_of(tx), p=project_id,
                )
            ],
        }  # fmt: skip
        # Tasks twice, page by page, because a zip file takes one entry at a time
        with z.open("project.json", "w") as f:
            f.write(_json(head)[:-1] + b',"tasks":[')
            between = b""

            def add(page: Sequence[dict[str, Any]], first: bytes) -> None:
                f.write(first + b",\n".join(_json(t) for t in page))

            async for page in _tasks(tx, project_id):
                # Here and below in a thread: a page can take a moment, and others are waiting
                await asyncio.to_thread(add, page, between)
                between = b",\n"
            f.write(b"]}\n")
        with z.open("tasks.csv", "w") as f:
            f.write(sheets.write([*TASK_HEAD, *_heads(project.fields)], []).encode())

            def tasks(page: Sequence[dict[str, Any]]) -> None:
                f.write(
                    sheets.rows(
                        [*_cells(project.code, t, names), *_custom(project.fields, t, names)]
                        for t in page
                    ).encode()
                )

            async for page in _tasks(tx, project_id):
                await asyncio.to_thread(tasks, page)
        with z.open("history.csv", "w") as f:
            f.write(sheets.write(HISTORY_HEAD, []).encode())

            def changes(page: Sequence[Any]) -> None:
                f.write(sheets.rows(_line(project.code, c, names) for c in page).encode())

            async for entries in _history(tx, project_id):
                await asyncio.to_thread(changes, entries)
    out.seek(0)
    return out


def _json(value: Any) -> bytes:
    return json.dumps(value, default=str, ensure_ascii=False).encode()


async def _tasks(tx: Tx, project_id: UUID) -> AsyncIterator[list[dict[str, Any]]]:
    after = 0
    while True:
        rows = await tx.all(
            "SELECT t.number, t.title, s.name AS status, s.category, t.priority, t.owner_id,"
            " ARRAY(SELECT c.user_id FROM work.task_contributor c WHERE c.org_id = t.org_id"
            "   AND c.task_id = t.id ORDER BY 1) AS contributor_ids,"
            " ARRAY(SELECT l.name FROM work.task_label x JOIN work.label l"
            "   ON l.org_id = x.org_id AND l.id = x.label_id WHERE x.org_id = t.org_id"
            "   AND x.task_id = t.id ORDER BY 1) AS labels,"
            " t.start_on, t.due_on, t.milestone, t.estimate_secs, t.custom, up.number AS parent,"
            " t.description,"
            " ARRAY(SELECT b.number || ' ' || d.kind || CASE WHEN d.lag_days = 0 THEN ''"
            "   ELSE to_char(d.lag_days, 'FMSG9999') END FROM work.dependency d JOIN work.task b"
            "   ON b.org_id = d.org_id AND b.id = d.before_id AND b.deleted_at IS NULL"
            "   WHERE d.org_id = t.org_id AND d.after_id = t.id ORDER BY b.number) AS waits_for,"
            " t.created_at, t.created_by, t.completed_at, t.id"
            " FROM work.task t JOIN work.workflow_status s"
            "   ON s.org_id = t.org_id AND s.id = t.status_id"
            " LEFT JOIN work.task up ON up.org_id = t.org_id AND up.id = t.parent_id"
            " WHERE t.org_id = :org AND t.project_id = :p AND t.deleted_at IS NULL"
            "   AND t.number > :after ORDER BY t.number LIMIT :n",
            org=org_of(tx), p=project_id, after=after, n=PAGE,
        )  # fmt: skip
        if rows:
            yield [dict(r._mapping) for r in rows]
        if len(rows) < PAGE:
            return
        after = rows[-1].number


def _cells(code: str, t: dict[str, Any], names: Mapping[UUID, str]) -> tuple[object, ...]:
    hours = None if t["estimate_secs"] is None else round(t["estimate_secs"] / 3600, 2)
    return (
        f"{code}-{t['number']}", t["title"], t["status"], t["category"],
        PRIORITIES[t["priority"]], names.get(t["owner_id"]),
        ", ".join(names.get(c, str(c)) for c in t["contributor_ids"]), ", ".join(t["labels"]),
        t["start_on"], t["due_on"], hours, f"{code}-{t['parent']}" if t["parent"] else None,
        plain(t["description"]), t["created_at"].isoformat(), names.get(t["created_by"]),
        t["completed_at"].isoformat() if t["completed_at"] else None, t["id"],
        "yes" if t["milestone"] else None,
        ", ".join(f"{code}-{w}" for w in t["waits_for"]),
    )  # fmt: skip


def _heads(fields: Sequence[CustomField]) -> list[str]:
    """After the fixed columns. A money column says its currency."""
    return [f"{f.name} ({f.currency})" if f.currency else f.name for f in fields]


def _custom(
    fields: Sequence[CustomField], t: dict[str, Any], names: Mapping[UUID, str]
) -> list[object]:
    out: list[object] = []
    for f in fields:
        value = t["custom"].get(str(f.id))
        if f.kind == "choice":
            value = next((c.name for c in f.choices if str(c.id) == value), None)
        out.append(_plain(f.kind, f.currency, value, names))
    return out


def _plain(kind: str, currency: str | None, value: Any, names: Mapping[UUID, str]) -> object:
    if value is None:
        return None
    if kind == "money" and currency:
        return money.major(value, currency)
    return names.get(UUID(value), value) if kind == "person" else value


async def _history(tx: Tx, project_id: UUID) -> AsyncIterator[Sequence[Any]]:
    at, last = None, None
    while True:
        rows = await tx.all(
            "SELECT c.at, c.id, c.actor_id, t.number, c.field, c.before, c.after FROM work.change c"
            # A task that moved away has another number now, which says nothing here
            " LEFT JOIN work.task t ON t.org_id = c.org_id AND t.project_id = c.project_id"
            "   AND t.id = c.task_id"
            " WHERE c.org_id = :org AND c.project_id = :p AND t.deleted_at IS NULL"
            " AND (CAST(:at AS timestamptz) IS NULL"
            "      OR (c.at, c.id) > (CAST(:at AS timestamptz), CAST(:id AS uuid)))"
            " ORDER BY c.at, c.id LIMIT :n",
            org=org_of(tx), p=project_id, at=at, id=last, n=PAGE,
        )  # fmt: skip
        if rows:
            yield rows
        if len(rows) < PAGE:
            return
        at, last = rows[-1].at, rows[-1].id


def _line(code: str, c: Any, names: Mapping[UUID, str]) -> tuple[object, ...]:
    return (
        c.at.isoformat(), names.get(c.actor_id), f"{code}-{c.number}" if c.number else None,
        c.field, _said(c.field, c.before, names), _said(c.field, c.after, names),
    )  # fmt: skip


def _said(field: str, value: Any, names: Mapping[UUID, str]) -> object:
    """A value from the history, in words."""
    if field == "description" and isinstance(value, dict):
        return plain(value)
    if field in ("owner_id", "lead_id") and value:
        return names.get(UUID(value), value)
    if field == "contributor_ids" and value:
        return ", ".join(names.get(UUID(v), v) for v in value)
    if field == "custom" and isinstance(value, dict):
        about, inner = value["field"], value["value"]
        if isinstance(inner, dict):
            inner = inner["name"]
        said = _plain(about["kind"], about["currency"], inner, names)
        return f"{about['name']}: {'nothing' if said is None else said}"
    if isinstance(value, dict):
        return value.get("name") or value.get("title")
    if isinstance(value, list):
        return ", ".join(str(_said("", v, names)) for v in value)
    return value
