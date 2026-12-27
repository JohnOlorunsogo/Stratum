"""Fields that a project adds to its tasks. Leads keep the list; whoever may edit a task may fill
them in.

A task keeps its values by the id of the field: text and links as text, numbers as numbers, money in
minor units of the field's currency, dates as plain dates, and people and choices by their id."""

import json
from collections.abc import Collection, Mapping, Sequence
from datetime import date
from typing import Any, Literal
from uuid import UUID, uuid7

from pydantic import BaseModel
from sqlalchemy.exc import IntegrityError

from core.kit.db import Tx
from core.kit.errors import Problem, not_found
from core.work import touch
from core.work.base import Stale, columns, hold, org_of, read
from core.work.history import Changed
from core.work.rich_text import safe_link

MOST = 30
MOST_CHOICES = 100
LONGEST = 2000
# Every whole number up to here is exact in a browser too
LARGEST = 10**15

type Kind = Literal["text", "number", "money", "date", "person", "choice", "link"]
type Value = str | int | float


class FieldChoice(BaseModel):
    id: UUID
    name: str


class CustomField(BaseModel):
    id: UUID
    name: str
    kind: Kind
    # For money only
    currency: str | None
    # For a choice only
    choices: list[FieldChoice]
    version: int


_FIELD = columns(CustomField)


async def of_project(tx: Tx, project_id: UUID) -> list[CustomField]:
    """In the order they were added."""
    rows = await tx.all(
        f"SELECT {_FIELD} FROM work.custom_field"  # noqa: S608
        " WHERE org_id = :org AND project_id = :p ORDER BY created_at, id",
        org=org_of(tx), p=project_id,
    )  # fmt: skip
    return [read(CustomField, r) for r in rows]


# --- values -----------------------------------------------------------------


def _fits(field: CustomField, value: Value, staff: Collection[UUID]) -> bool:
    match field.kind:
        case "text":
            return isinstance(value, str) and 0 < len(value) <= LONGEST
        case "link":
            return safe_link(value)
        case "number":
            return not isinstance(value, str) and abs(value) <= LARGEST
        case "money":
            return isinstance(value, int) and abs(value) <= LARGEST
        case "date":
            try:
                return date.fromisoformat(str(value)).isoformat() == value
            except ValueError:
                return False
        case "person":
            return value in {str(s) for s in staff}
        case "choice":
            return value in {str(c.id) for c in field.choices}


_WANTS: dict[Kind, str] = {
    "text": "text",
    "number": "a number",
    "money": "an amount in minor units",
    "date": "a date",
    "person": "a member of the project",
    "choice": "one of its choices",
    "link": "a web or email address",
}


def changes(
    known: Sequence[CustomField],
    before: Mapping[str, Any],
    values: Mapping[str, Value | None],
    staff: Collection[UUID],
) -> list[Changed]:
    """Checks new values, and says for the history what they change. Hold the project first, so that
    no field or choice goes meanwhile."""
    by_id = {str(f.id): f for f in known}
    out = []
    for key, value in values.items():
        field = by_id.get(key)
        if field is None:
            raise Problem(422, "unknown_field", "The project has no such field")
        if value is not None and not _fits(field, value, staff):
            raise Problem(422, "wrong_value", f"{field.name} takes {_WANTS[field.kind]}")
        out.append(Changed("custom", _noted(field, before.get(key)), _noted(field, value)))
    return out


def _about(field: CustomField) -> dict[str, Any]:
    """With its name, because a field can change or go later."""
    return field.model_dump(mode="json", include={"id", "name", "kind", "currency"})


def _noted(field: CustomField, value: Any) -> dict[str, Any]:
    if field.kind == "choice" and value is not None:
        value = next((c.model_dump(mode="json") for c in field.choices if str(c.id) == value), None)
    return {"field": _about(field), "value": value}


def said(known: Sequence[CustomField], values: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    """The values in words that make sense outside this project too, by the name of the field."""
    return {
        f"{f.name.casefold()} {f.kind} {f.currency}": _noted(f, values[str(f.id)])
        for f in known
        if str(f.id) in values
    }


def plain(noted: Mapping[str, Any]) -> Any:
    """What it says, whichever project says it."""
    value = noted["value"]
    return value["name"].casefold() if isinstance(value, dict) else value


# --- the list ---------------------------------------------------------------


async def _changed(tx: Tx, project_id: UUID, before: str | None, after: str | None) -> None:
    await touch.project(tx, project_id, "fields", Changed("fields", before, after))


def _taken(e: IntegrityError) -> Problem | None:
    if "custom_field_name" in str(e.orig):
        return Problem(409, "field_taken", "The project already has a field with this name")
    return None


def _different(names: Sequence[str]) -> None:
    if len({n.casefold() for n in names}) != len(names):
        raise Problem(422, "same_choices", "Every choice needs a name of its own")


async def add(
    tx: Tx, project_id: UUID, name: str, kind: Kind, currency: str | None, choices: Sequence[str]
) -> CustomField:
    _different(choices)
    # First, so two people cannot pass the limit together
    await hold(tx, project_id)
    if len(await of_project(tx, project_id)) >= MOST:
        raise Problem(409, "too_many_fields", f"A project holds at most {MOST} fields")
    options = [FieldChoice(id=uuid7(), name=c) for c in choices]
    try:
        row = await tx.one(
            "INSERT INTO work.custom_field (org_id, project_id, name, kind, currency, choices)"  # noqa: S608
            " VALUES (:org, :p, :name, :kind, :currency, CAST(:choices AS jsonb))"
            f" RETURNING {_FIELD}",
            org=org_of(tx), p=project_id, name=name, kind=kind, currency=currency,
            choices=_json(options),
        )  # fmt: skip
    except IntegrityError as e:
        raise _taken(e) or e from e
    await _changed(tx, project_id, None, name)
    return read(CustomField, row)


async def change(
    tx: Tx, project_id: UUID, field_id: UUID, version: int, name: str,
    choices: Sequence[tuple[UUID | None, str]] | None,
) -> CustomField:  # fmt: skip
    """`choices` is the whole list: one without an id is new, and one left out goes, from every task
    that has it too. Raises Stale when someone else changed the field first."""
    # Nobody may pick a choice that is going, so this waits for every other change
    await hold(tx, project_id, "UPDATE")
    now = await _one(tx, project_id, field_id)
    if now.version != version:
        raise Stale(now, now.version)
    options = now.choices
    if choices is not None:
        if now.kind != "choice":
            raise Problem(422, "no_choices", "Only a choice field has choices")
        _different([c for _, c in choices])
        kept = [i for i, _ in choices if i is not None]
        if len(set(kept)) != len(kept) or not set(kept) <= {c.id for c in now.choices}:
            raise Problem(422, "unknown_choice", "The field has no such choice")
        options = [FieldChoice(id=i or uuid7(), name=c) for i, c in choices]
    if name == now.name and options == now.choices:
        return now
    gone = {c.id for c in now.choices} - {c.id for c in options}
    if gone:
        await _clear(tx, project_id, now, gone)
    try:
        row = await tx.one(
            "UPDATE work.custom_field SET name = :name, choices = CAST(:choices AS jsonb),"  # noqa: S608
            f" version = version + 1 WHERE org_id = :org AND id = :id RETURNING {_FIELD}",
            org=org_of(tx), id=field_id, name=name, choices=_json(options),
        )  # fmt: skip
    except IntegrityError as e:
        raise _taken(e) or e from e
    await _changed(tx, project_id, now.name, name)
    return read(CustomField, row)


async def remove(tx: Tx, project_id: UUID, field_id: UUID) -> None:
    """Its values go from every task too. The history of each task keeps what it was."""
    await hold(tx, project_id, "UPDATE")
    now = await _one(tx, project_id, field_id)
    await _clear(tx, project_id, now, None)
    await tx.run(
        "DELETE FROM work.custom_field WHERE org_id = :org AND id = :id",
        org=org_of(tx), id=field_id,
    )  # fmt: skip
    await _changed(tx, project_id, now.name, None)


async def _clear(tx: Tx, project_id: UUID, field: CustomField, gone: set[UUID] | None) -> None:
    """Takes a field off its tasks, or only some of its choices. In one statement each, because
    thousands of tasks can have it."""
    ids: dict[str, Any] = {"org": org_of(tx), "p": project_id, "f": str(field.id)}
    which = " WHERE org_id = :org AND project_id = :p AND jsonb_exists(custom, :f)"
    if gone is not None:
        which += " AND custom ->> :f = ANY(:gone)"
        ids["gone"] = [str(g) for g in gone]
    value = "custom -> :f"
    names = {}
    if field.kind == "choice":
        value = "CAST(:names AS jsonb) -> (custom ->> :f)"
        names = {"names": json.dumps({str(c.id): c.model_dump(mode="json") for c in field.choices})}
    await tx.run(
        "INSERT INTO work.change (org_id, project_id, task_id, actor_id, field, before, after)"  # noqa: S608
        " SELECT org_id, project_id, id, :by, 'custom',"
        f"  jsonb_build_object('field', CAST(:about AS jsonb), 'value', {value}),"
        "   jsonb_build_object('field', CAST(:about AS jsonb), 'value', NULL)"
        f" FROM work.task{which}",
        **ids, **names, by=tx.user_id, about=json.dumps(_about(field)),
    )  # fmt: skip
    await tx.run(
        f"UPDATE work.task SET custom = custom - :f, version = version + 1{which}",  # noqa: S608
        **ids,
    )


def possible(
    fields: Sequence[CustomField], values: Mapping[str, Any], staff: Collection[UUID]
) -> dict[str, Any]:
    """Without the values that these fields cannot hold any more."""
    known = {str(f.id): f for f in fields}
    out = {}
    for key, value in values.items():
        field = known.get(key)
        if field is None:
            continue
        if value is not None:
            if field.kind == "choice" and value not in {str(c.id) for c in field.choices}:
                continue
            if field.kind == "person" and value not in {str(s) for s in staff}:
                continue
        out[key] = value
    return out


async def _one(tx: Tx, project_id: UUID, field_id: UUID) -> CustomField:
    row = await tx.one(
        f"SELECT {_FIELD} FROM work.custom_field"  # noqa: S608
        " WHERE org_id = :org AND project_id = :p AND id = :id",
        org=org_of(tx), p=project_id, id=field_id,
    )  # fmt: skip
    if row is None:
        raise not_found()
    return read(CustomField, row)


def _json(choices: Sequence[FieldChoice]) -> str:
    return json.dumps([c.model_dump(mode="json") for c in choices])
