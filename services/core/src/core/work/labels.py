"""Labels of a project. Leads and managers keep the list; whoever may edit a task may use it."""

from collections.abc import Sequence
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy.exc import IntegrityError

from core.kit.db import Tx
from core.kit.errors import Problem, not_found
from core.work import history, touch
from core.work.base import columns, hold, org_of, read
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
    await touch.project(tx, project_id, "labels", change)


def _taken(e: IntegrityError) -> Problem | None:
    if "label_name" in str(e.orig):
        return Problem(409, "label_taken", "The project already has a label with this name")
    return None


async def create(tx: Tx, project_id: UUID, name: str) -> Label:
    # First, so two people cannot pass the limit together
    await hold(tx, project_id)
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


async def create_many(tx: Tx, project_id: UUID, names: Sequence[str]) -> None:
    """New ones, checked already."""
    if not names:
        return
    await hold(tx, project_id)
    try:
        await tx.run(
            "INSERT INTO work.label (org_id, project_id, name)"
            " SELECT :org, :p, unnest(CAST(:names AS text[]))",
            org=org_of(tx), p=project_id, names=list(names),
        )  # fmt: skip
    except IntegrityError as e:
        raise _taken(e) or e from e
    if len(await of_project(tx, project_id)) > MOST:
        raise Problem(409, "too_many_labels", f"A project holds at most {MOST} labels")
    await _changed(tx, project_id, Changed("labels", None, names[-1]))
    await history.note_all(
        tx, [(project_id, None, Changed("labels", None, name)) for name in names[:-1]]
    )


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
    """Also takes it off every task that has it. The history of each keeps that it did."""
    # Alone, because it changes many tasks
    await hold(tx, project_id, "UPDATE")
    now = await _one(tx, project_id, label_id)
    ids = {"org": org_of(tx), "id": label_id}
    await tx.run(
        "INSERT INTO work.change (org_id, project_id, task_id, actor_id, field, before, after)"
        " SELECT x.org_id, x.project_id, x.task_id, :by, 'label_ids', n.had, coalesce(n.has, '[]')"
        " FROM work.task_label x CROSS JOIN LATERAL ("
        "   SELECT jsonb_agg(said ORDER BY l.id) AS had,"
        "          jsonb_agg(said ORDER BY l.id) FILTER (WHERE l.id <> :id) AS has"
        "   FROM work.task_label y JOIN work.label l ON l.org_id = y.org_id AND l.id = y.label_id"
        "   CROSS JOIN LATERAL (SELECT jsonb_build_object('id', l.id, 'name', l.name) AS said) s"
        "   WHERE y.org_id = x.org_id AND y.task_id = x.task_id) n"
        " WHERE x.org_id = :org AND x.label_id = :id",
        **ids, by=tx.user_id,
    )  # fmt: skip
    await tx.run(
        "UPDATE work.task SET version = version + 1 WHERE org_id = :org AND id IN"
        " (SELECT task_id FROM work.task_label WHERE org_id = :org AND label_id = :id)",
        **ids,
    )
    await tx.run("DELETE FROM work.label WHERE org_id = :org AND id = :id", **ids)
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
