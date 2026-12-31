"""What happened in a project since its last status, and how it stands now: what its lead needs to
write the next one. Tasks and dates only, never who did or missed what."""

from datetime import date, datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel

from core.kit.db import Tx
from core.work import summary, updates
from core.work.base import org_of, read
from core.work.projects import ProjectStatus
from core.work.summary import Part, ProjectSummary
from core.work.updates import Update

# Of each list
MOST = 10


class Finished(BaseModel):
    id: UUID
    title: str
    milestone: bool
    at: datetime


class Moved(BaseModel):
    """A task that is still to be done, with another date than it had then."""

    id: UUID
    title: str
    milestone: bool
    before: date
    # Null: it has none any more
    after: date | None


class ProjectNews(BaseModel):
    name: str
    status: ProjectStatus
    start_on: date | None
    due_on: date | None
    # What it was at the last status, if that was another day
    was_due_on: date | None
    # Of the last status. Without one, of the project's beginning
    since: datetime
    last: Update | None
    now: ProjectSummary
    # Milestones first, then the newest
    finished: list[Finished]
    finished_count: int
    added_count: int
    # Milestones first, then the furthest
    moved: list[Moved]
    moved_count: int
    # Milestones still to come, the next ones first
    ahead: list[Part]
    # Nothing of all this is new since the last status. Without one, everything is
    quiet: bool


_TASKS = (
    " FROM work.task t JOIN work.workflow_status s ON s.org_id = t.org_id AND s.id = t.status_id"
    " WHERE t.org_id = :org AND t.project_id = :p AND t.deleted_at IS NULL"
    " AND s.category <> 'cancelled'"
)
# The first change since then says what the date was. One that was only set for the first time has
# not moved
_MOVED = (
    "WITH c AS (SELECT DISTINCT ON (task_id) task_id, before FROM work.change"  # noqa: S608
    "   WHERE org_id = :org AND project_id = :p AND field = 'due_on' AND at > :since"
    "     AND task_id IS NOT NULL ORDER BY task_id, at, id),"
    " m AS (SELECT t.id, t.title, t.milestone, CAST(c.before #>> '{}' AS date) AS before,"
    "     t.due_on AS after FROM c JOIN work.task t ON t.org_id = :org AND t.id = c.task_id"
    "   JOIN work.workflow_status s ON s.org_id = t.org_id AND s.id = t.status_id"
    "   WHERE t.project_id = :p AND t.deleted_at IS NULL"
    "     AND s.category NOT IN ('done', 'cancelled'))"
    " SELECT *, count(*) OVER () AS total FROM m"
    " WHERE before IS NOT NULL AND before IS DISTINCT FROM after"
    f" ORDER BY milestone DESC, abs(after - before) DESC NULLS FIRST, id LIMIT {MOST}"
)


async def of_project(tx: Tx, project_id: UUID, today: date) -> ProjectNews | None:
    """`today` is where the reader is. None when there is no such project."""
    given: dict[str, Any] = {"org": org_of(tx), "p": project_id}
    project = await tx.one(
        "SELECT name, status, start_on, due_on, created_at FROM work.project"
        " WHERE org_id = :org AND id = :p AND deleted_at IS NULL",
        **given,
    )
    if project is None:
        return None
    last = next(iter(await updates.of_project(tx, project_id, before=None, limit=1)), None)
    given["since"] = since = last.at if last else project.created_at
    done = await tx.all(
        "SELECT t.id, t.title, t.milestone, t.completed_at AS at, count(*) OVER () AS total"
        f"{_TASKS} AND s.category = 'done' AND t.completed_at > :since"
        f" ORDER BY t.milestone DESC, t.completed_at DESC, t.id LIMIT {MOST}",
        **given,
    )
    moved = await tx.all(_MOVED, **given)
    was_due = await tx.value(
        "SELECT before #>> '{}' FROM work.change WHERE org_id = :org AND project_id = :p"
        " AND task_id IS NULL AND field = 'due_on' AND at > :since ORDER BY at, id LIMIT 1",
        **given,
    )
    was_due_on = date.fromisoformat(was_due) if was_due else None
    now = await summary.of_project(tx, project_id, today)
    # One that is late was late then too, unless it was due since. The day of the status counts as
    # since: where the lead is, it may have been another day
    something = last is None or await tx.value(
        f"SELECT EXISTS (SELECT{_TASKS} AND (t.created_at > :since"  # noqa: S608
        "   OR s.category = 'done' AND t.completed_at > :since"
        "   OR s.category <> 'done' AND t.due_on < :today"
        "     AND t.due_on >= CAST(:since AS timestamptz)::date))"
        " OR EXISTS (SELECT FROM work.change WHERE org_id = :org AND project_id = :p"
        "   AND at > :since AND (task_id IS NULL AND field = 'status'"
        "     OR field IN ('waits_for_client', 'approval')))",
        **given,
        today=today,
    )
    was_due_on = None if was_due_on == project.due_on else was_due_on
    return ProjectNews(
        name=project.name, status=project.status, start_on=project.start_on,
        due_on=project.due_on, was_due_on=was_due_on,
        since=since, last=last, now=now,
        finished=[read(Finished, r) for r in done], finished_count=done[0].total if done else 0,
        added_count=await tx.value(
            f"SELECT count(*){_TASKS} AND t.created_at > :since",
            **given,
        ),
        moved=[read(Moved, r) for r in moved], moved_count=moved[0].total if moved else 0,
        ahead=[m for m in now.milestone_items if not m.done and not m.late],
        quiet=not (something or moved or was_due_on),
    )  # fmt: skip
