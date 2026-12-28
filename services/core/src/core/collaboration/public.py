"""What other parts may use from the collaboration module."""

from collections.abc import Collection
from uuid import UUID

from core.collaboration import approvals, comments
from core.collaboration.happenings import (
    APPROVAL_DECIDED,
    APPROVAL_REQUESTED,
    COMMENT_ADDED,
    COMMENT_CHANGED,
    Standing,
)
from core.collaboration.taking import TAKING
from core.kit.db import Module
from core.kit.mine import Mine, mine
from core.kit.rich_text import plain
from core.kit.runtime import Runtime

__all__ = [
    "APPROVAL_DECIDED",
    "APPROVAL_REQUESTED",
    "COMMENT_ADDED",
    "COMMENT_CHANGED",
    "TAKING",
    "Standing",
    "about_person",
    "files_on_record",
    "standing_of",
    "still_asked",
    "still_asked_since",
    "thread_people",
]


async def still_asked(run: Runtime, org_id: UUID, projects: Collection[UUID]) -> set[UUID]:
    """The files and milestones of these projects that wait for a client to decide."""
    if not projects:
        return set()
    async with run.db.transaction(Module.COLLABORATION, org_id=org_id) as tx:
        return await approvals.asked_about(tx, projects)


async def still_asked_since(
    run: Runtime, org_id: UUID, projects: Collection[UUID]
) -> list[approvals.Asked]:
    if not projects:
        return []
    async with run.db.transaction(Module.COLLABORATION, org_id=org_id) as tx:
        return await approvals.asked_since(tx, projects)


async def files_on_record(run: Runtime, org_id: UUID, ids: Collection[UUID]) -> set[UUID]:
    """Those a client has decided on. The record says which version, so that must stay there."""
    if not ids:
        return set()
    async with run.db.transaction(Module.COLLABORATION, org_id=org_id) as tx:
        return await approvals.on_record(tx, "file", ids)


async def standing_of(
    run: Runtime, org_id: UUID, project_id: UUID, task_id: UUID
) -> Standing | None:
    """What the client of this project said last about a milestone, or that they still have to."""
    async with run.db.transaction(Module.COLLABORATION, org_id=org_id) as tx:
        found = await approvals.about(tx, "task", task_id)
    return next((a.standing for a in found if a.project_id == project_id), None)


async def thread_people(run: Runtime, org_id: UUID, thread: UUID) -> set[UUID]:
    """Everyone who said something in it that still stands."""
    async with run.db.transaction(Module.COLLABORATION, org_id=org_id) as tx:
        return await comments.speakers(tx, thread)


async def about_person(run: Runtime, org_id: UUID, user_id: UUID) -> Mine:
    """For their own copy."""
    found = await mine(run, Module.COLLABORATION, org_id, user_id, _MINE)
    for comment in found["comments"]:
        comment["body"] = plain(comment["body"])
    return found


_MINE = {
    "comments": (
        "SELECT project_id, about, about_id, body, created_at, edited_at"
        " FROM collaboration.comment"
        " WHERE org_id = :org AND author_id = :who AND deleted_at IS NULL ORDER BY id"
    ),
    "decisions": (
        "SELECT approval_id, number, state, decided_name, decided_at, reason"
        " FROM collaboration.approval_round"
        " WHERE org_id = :org AND decided_by = :who ORDER BY decided_at"
    ),
}
