"""Saved views: a filter, an order, a grouping and columns under a name. Anyone who may see the
project can keep their own. Leads and managers can share one with the whole project."""

import json
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy.exc import IntegrityError

from core.kit.db import Tx
from core.kit.errors import Problem, not_found
from core.work import touch
from core.work.base import Stale, columns, hold, org_of, read
from core.work.filters import _ID, Filter
from core.work.history import Changed

MOST = 50

Column = Annotated[
    str,
    StringConstraints(
        pattern=rf"^(number|status|owner|contributors|priority|start_on|due_on|estimate_secs|{_ID})$"
    ),
]


class Settings(Filter):
    show: Literal["list", "board", "gantt", "calendar"] = "list"
    group: str | None = Field(default=None, pattern=rf"^(status|owner|priority|{_ID})$")
    columns: list[Column] | None = Field(
        default=None, max_length=40, description="Beside the title. Null for the usual ones"
    )


class SavedView(BaseModel):
    id: UUID
    name: str
    shared: bool
    settings: Settings
    version: int


_VIEW = columns(SavedView)


async def of_project(tx: Tx, project_id: UUID) -> list[SavedView]:
    """The shared ones, and this person's own."""
    rows = await tx.all(
        f"SELECT {_VIEW} FROM work.saved_view WHERE org_id = :org AND project_id = :p"  # noqa: S608
        " AND (shared OR created_by = :me) ORDER BY shared DESC, lower(name)",
        org=org_of(tx), p=project_id, me=tx.user_id,
    )  # fmt: skip
    return [read(SavedView, r) for r in rows]


async def get(tx: Tx, project_id: UUID, view_id: UUID) -> SavedView:
    """Nobody can tell whether someone else has one of their own."""
    row = await tx.one(
        f"SELECT {_VIEW} FROM work.saved_view WHERE org_id = :org AND project_id = :p"  # noqa: S608
        " AND id = :id AND (shared OR created_by = :me)",
        org=org_of(tx), p=project_id, id=view_id, me=tx.user_id,
    )  # fmt: skip
    if row is None:
        raise not_found()
    return read(SavedView, row)


def _taken(e: IntegrityError) -> Problem | None:
    if "view_name" in str(e.orig):
        return Problem(409, "view_taken", "There is already a view with this name")
    return None


async def _tell(
    tx: Tx, project_id: UUID, before: SavedView | None, after: SavedView | None
) -> None:
    """The project hears of shared views only. What someone keeps for themself is nobody's news."""
    was = before.name if before and before.shared else None
    now = after.name if after and after.shared else None
    if was or now:
        await touch.project(tx, project_id, "views", Changed("views", was, now))


async def add(tx: Tx, project_id: UUID, name: str, shared: bool, settings: Settings) -> SavedView:
    # First, so two people cannot pass the limit together
    await hold(tx, project_id)
    if sum(v.shared == shared for v in await of_project(tx, project_id)) >= MOST:
        raise Problem(409, "too_many_views", f"There is room for {MOST} views")
    try:
        row = await tx.one(
            "INSERT INTO work.saved_view (org_id, project_id, name, shared, settings, created_by)"  # noqa: S608
            f" VALUES (:org, :p, :name, :shared, CAST(:settings AS jsonb), :me) RETURNING {_VIEW}",
            org=org_of(tx), p=project_id, name=name, shared=shared, settings=_json(settings),
            me=tx.user_id,
        )  # fmt: skip
    except IntegrityError as e:
        raise _taken(e) or e from e
    view = read(SavedView, row)
    await _tell(tx, project_id, None, view)
    return view


async def change(
    tx: Tx, project_id: UUID, view_id: UUID, version: int, **values: Any
) -> SavedView:  # fmt: skip
    """Raises Stale when someone else changed it first."""
    await hold(tx, project_id)
    now = await get(tx, project_id, view_id)
    if now.version != version:
        raise Stale(now, now.version)
    new = now.model_copy(update=values)
    if new == now:
        return now
    try:
        row = await tx.one(
            "UPDATE work.saved_view SET name = :name, shared = :shared,"  # noqa: S608
            " settings = CAST(:settings AS jsonb), version = version + 1,"
            # Whoever shares a view, or takes it back, is the one it belongs to
            " created_by = CASE WHEN shared = :shared THEN created_by ELSE :me END"
            f" WHERE org_id = :org AND id = :id RETURNING {_VIEW}",
            org=org_of(tx), id=view_id, name=new.name, shared=new.shared,
            settings=_json(new.settings), me=tx.user_id,
        )  # fmt: skip
    except IntegrityError as e:
        raise _taken(e) or e from e
    await _tell(tx, project_id, now, new)
    return read(SavedView, row)


async def remove(tx: Tx, project_id: UUID, view_id: UUID) -> None:
    await hold(tx, project_id)
    now = await get(tx, project_id, view_id)
    await tx.run(
        "DELETE FROM work.saved_view WHERE org_id = :org AND id = :id",
        org=org_of(tx), id=view_id,
    )  # fmt: skip
    await _tell(tx, project_id, now, None)


def _json(settings: Settings) -> str:
    return json.dumps(settings.model_dump(mode="json", exclude_defaults=True))
