"""Labels of a project. Leads and managers keep the list; whoever may edit a task may use it."""

from uuid import UUID

from pydantic import BaseModel
from sqlalchemy.exc import IntegrityError

from core.kit import events
from core.kit.db import Tx
from core.kit.errors import Problem, not_found
from core.kit.events import EventData
from core.work import history
from core.work.base import columns, org_of, read
from core.work.happenings import PROJECT_CHANGED
from core.work.history import Changed

MOST = 100


class Label(BaseModel):
    id: UUID
    name: str


_LABEL = columns(Label)


async def of_project(tx: Tx, project_id: UUID) -> list[Label]:
    rows = await tx.all(
        f"SELECT {_LABEL} FROM work.label WHERE org_id = :org AND project_id = :p"  # noqa: S608
        " ORDER BY lower(name)",
        org=org_of(tx), p=project_id,
    )  # fmt: skip
    return [read(Label, r) for r in rows]


async def pick(tx: Tx, project_id: UUID, wanted: set[UUID]) -> dict[UUID, Label]:
    """Holds the labels until the change is saved, so none disappears halfway."""
    rows = await tx.all(
        f"SELECT {_LABEL} FROM work.label WHERE org_id = :org AND project_id = :p"  # noqa: S608
        " AND id = ANY(:ids) ORDER BY id FOR KEY SHARE",
        org=org_of(tx), p=project_id, ids=list(wanted),
    )  # fmt: skip
    if len(rows) != len(wanted):
        raise Problem(422, "unknown_label", "The project has no such label")
    return {r.id: read(Label, r) for r in rows}


async def _changed(tx: Tx, project_id: UUID, change: Changed) -> None:
    version: int | None = await tx.value(
        "UPDATE work.project SET version = version + 1"
        " WHERE org_id = :org AND id = :p AND deleted_at IS NULL RETURNING version",
        org=org_of(tx), p=project_id,
    )  # fmt: skip
    if version is None:
        raise not_found()
    await events.emit(
        tx, PROJECT_CHANGED, subject=project_id, key=project_id,
        data=EventData(version=version, changed=["labels"]),
    )  # fmt: skip
    await history.note(tx, project_id, None, [change])


def _taken(e: IntegrityError) -> Problem | None:
    if "label_name" in str(e.orig):
        return Problem(409, "label_taken", "The project already has a label with this name")
    return None


async def create(tx: Tx, project_id: UUID, name: str) -> Label:
    # First, because it locks the project, so two people cannot pass the limit together
    await _changed(tx, project_id, Changed("labels", None, name))
    if len(await of_project(tx, project_id)) >= MOST:
        raise Problem(409, "too_many_labels", f"A project holds at most {MOST} labels")
    try:
        row = await tx.one(
            "INSERT INTO work.label (org_id, project_id, name)"  # noqa: S608
            f" VALUES (:org, :p, :name) RETURNING {_LABEL}",
            org=org_of(tx), p=project_id, name=name,
        )  # fmt: skip
    except IntegrityError as e:
        raise _taken(e) or e from e
    return read(Label, row)


async def rename(tx: Tx, project_id: UUID, label_id: UUID, name: str) -> Label:
    now = await _one(tx, project_id, label_id)
    if now.name == name:
        return now
    await _changed(tx, project_id, Changed("labels", now.name, name))
    try:
        await tx.run(
            "UPDATE work.label SET name = :name WHERE org_id = :org AND id = :id",
            org=org_of(tx), id=label_id, name=name,
        )  # fmt: skip
    except IntegrityError as e:
        raise _taken(e) or e from e
    return Label(id=label_id, name=name)


async def remove(tx: Tx, project_id: UUID, label_id: UUID) -> None:
    """Also takes it off every task that has it."""
    now = await _one(tx, project_id, label_id)
    # Before the event, in the order a task's change goes too: label, then event. The other way
    # round, the two could wait for each other
    await tx.run(
        "DELETE FROM work.label WHERE org_id = :org AND id = :id", org=org_of(tx), id=label_id
    )
    await _changed(tx, project_id, Changed("labels", now.name, None))


async def _one(tx: Tx, project_id: UUID, label_id: UUID) -> Label:
    row = await tx.one(
        f"SELECT {_LABEL} FROM work.label"  # noqa: S608
        " WHERE org_id = :org AND project_id = :p AND id = :id",
        org=org_of(tx), p=project_id, id=label_id,
    )  # fmt: skip
    if row is None:
        raise not_found()
    return read(Label, row)
