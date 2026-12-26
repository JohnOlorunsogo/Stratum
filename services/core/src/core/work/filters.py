"""Which tasks of a project to show, and in what order. Only the server decides it, so the list, the
board and every saved view agree."""

from datetime import date
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import Field, StringConstraints

from core.kit.api import Body
from core.kit.db import Tx
from core.work import fields
from core.work.base import org_of

_ID = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
Who = Annotated[str, StringConstraints(pattern=rf"^(me|none|{_ID})$")]
FieldIs = Annotated[str, StringConstraints(pattern=rf"^{_ID}:(me|none|{_ID})$")]
Priority = Annotated[int, Field(ge=0, le=3)]


class Filter(Body):
    """Values of one kind widen the choice, and each further kind narrows it."""

    q: str | None = Field(
        default=None, min_length=1, max_length=200, description="Part of the title, or a number"
    )
    status: list[UUID] = Field(default=[], max_length=50)
    owner: list[Who] = Field(default=[], max_length=50, description="A person, `me` or `none`")
    label: list[UUID] = Field(default=[], max_length=50)
    priority: list[Priority] = Field(default=[], max_length=4)
    due: Literal["overdue", "today", "week", "none"] | None = None
    field: list[FieldIs] = Field(
        default=[], max_length=100,
        description="`<field>:<value>` for the project's own choice and person fields. The value"
        " is a choice, a person, `me` or `none`",
    )  # fmt: skip
    sort: str | None = Field(
        default=None,
        pattern=rf"^-?(number|title|status|priority|start_on|due_on|estimate_secs|{_ID})$",
        description="What to sort by, or one of the project's own fields. A minus turns it round."
        " Without it, the order of the plan",
    )


_SORTS = {
    "number": "t.number",
    "title": "lower(t.title)",
    "status": "s.position",
    "priority": "t.priority",
    "start_on": "t.start_on",
    "due_on": "t.due_on",
    "estimate_secs": "t.estimate_secs",
}


async def _order(tx: Tx, project_id: UUID, sort: str | None) -> tuple[str, dict[str, Any]]:
    """What is empty comes last, either way round."""
    if sort is None:
        return "", {}
    what, way = sort.removeprefix("-"), "DESC" if sort.startswith("-") else "ASC"
    if what in _SORTS:
        return f"{_SORTS[what]} {way} NULLS LAST, ", {}
    # A view can outlive a field it sorts by. Then it is in the order of the plan
    field = next((f for f in await fields.of_project(tx, project_id) if str(f.id) == what), None)
    if field is None or field.kind == "person":
        return "", {}
    value, given = "lower(t.custom ->> :by)", {"by": what}
    if field.kind in ("number", "money"):
        value = "CAST(t.custom ->> :by AS numeric)"
    elif field.kind == "choice":
        value = "array_position(CAST(:choices AS text[]), t.custom ->> :by)"
        return f"{value} {way} NULLS LAST, ", given | {
            "choices": [str(c.id) for c in field.choices]
        }
    return f"{value} {way} NULLS LAST, ", given


def _people(column: str, wanted: list[str], me: UUID | None, name: str) -> tuple[str, list[str]]:
    ids = [str(me) if w == "me" else w for w in wanted if w != "none"]
    empty = f" OR {column} IS NULL" if "none" in wanted else ""
    return f" AND (CAST({column} AS text) = ANY(:{name}){empty})", ids


async def matching(tx: Tx, project_id: UUID, wanted: Filter, today: date) -> list[UUID]:
    """The ids of the tasks, in order. `today` is where the reader is."""
    where, given = "", dict[str, Any]()
    if wanted.q:
        where += " AND (position(lower(:q) in lower(t.title)) > 0 OR t.number = :number)"
        # WEB-12, or only 12
        tail = wanted.q.rpartition("-")[2]
        given |= {"q": wanted.q, "number": int(tail) if tail.isdecimal() and len(tail) < 10 else 0}
    if wanted.status:
        where += " AND t.status_id = ANY(:status)"
        given["status"] = wanted.status
    if wanted.owner:
        more, given["owner"] = _people("t.owner_id", wanted.owner, tx.user_id, "owner")
        where += more
    if wanted.label:
        where += (
            " AND EXISTS (SELECT FROM work.task_label l WHERE l.org_id = t.org_id"
            " AND l.task_id = t.id AND l.label_id = ANY(:label))"
        )
        given["label"] = wanted.label
    if wanted.priority:
        where += " AND t.priority = ANY(:priority)"
        given["priority"] = wanted.priority
    by_field: dict[str, list[str]] = {}
    for one in wanted.field:
        field, _, value = one.partition(":")
        by_field.setdefault(field, []).append(value)
    for i, (field, values) in enumerate(by_field.items()):
        more, given[f"values{i}"] = _people(
            f"(t.custom ->> :field{i})", values, tx.user_id, f"values{i}"
        )
        where += more
        given[f"field{i}"] = field
    if wanted.due:
        given["today"] = today
        where += {
            "overdue": " AND t.due_on < :today AND s.category NOT IN ('done', 'cancelled')",
            "today": " AND t.due_on = :today",
            # Up to and with Sunday
            "week": " AND t.due_on >= :today"
            " AND t.due_on < date_trunc('week', CAST(:today AS date)) + interval '7 days'",
            "none": " AND t.due_on IS NULL",
        }[wanted.due]
        if wanted.due == "none":
            del given["today"]
    order, more_given = await _order(tx, project_id, wanted.sort)
    rows = await tx.all(
        "SELECT t.id FROM work.task t JOIN work.workflow_status s"  # noqa: S608
        "   ON s.org_id = t.org_id AND s.project_id = t.project_id AND s.id = t.status_id"
        f" WHERE t.org_id = :org AND t.project_id = :p AND t.deleted_at IS NULL{where}"
        f" ORDER BY {order}t.rank, t.id",
        org=org_of(tx), p=project_id, **given, **more_given,
    )  # fmt: skip
    return [r.id for r in rows]
