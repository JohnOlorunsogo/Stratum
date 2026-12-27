"""What happened in a project, kept from the events as they come by."""

from collections.abc import Sequence
from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel

from core.collaboration import comments
from core.collaboration.base import About, org_of
from core.collaboration.happenings import (
    APPROVAL_DECIDED,
    APPROVAL_REQUESTED,
    APPROVAL_WITHDRAWN,
    COMMENT_ADDED,
)
from core.file.public import FILE_MOVED, file_facts
from core.kit.db import Module, Tx
from core.kit.events import Envelope, Reader
from core.kit.runtime import Runtime
from core.work.public import PROJECT_PURGED, TASK_PURGED, places_of

Topic = Literal["tasks", "comments", "files", "approvals", "plan", "project"]
# Everything the feed tells of. An event that is not here is not shown to anyone
SHOWN: dict[str, tuple[Topic, About]] = {
    "work.project.created": ("project", "project"),
    "work.project.changed": ("project", "project"),
    "work.project.members_changed": ("project", "project"),
    "work.task.created": ("tasks", "task"),
    "work.task.changed": ("tasks", "task"),
    "work.task.moved": ("tasks", "task"),
    "work.task.trashed": ("tasks", "task"),
    "work.task.restored": ("tasks", "task"),
    "work.plan.changed": ("plan", "project"),
    COMMENT_ADDED.name: ("comments", "task"),
    APPROVAL_REQUESTED.name: ("approvals", "task"),
    APPROVAL_DECIDED.name: ("approvals", "task"),
    APPROVAL_WITHDRAWN.name: ("approvals", "task"),
    "file.version.ready": ("files", "file"),
    "file.version.blocked": ("files", "file"),
    "file.file.deleted": ("files", "file"),
}
# Says nothing by itself: where a card lies, and what follows from another change
_SILENT = {"rank"}


_GONE: dict[str, About] = {
    TASK_PURGED.name: "task", PROJECT_PURGED.name: "project", "file.file.deleted": "file",
}  # fmt: skip


class Happening(BaseModel):
    id: UUID
    project_id: UUID
    at: datetime
    actor_id: UUID | None
    topic: Topic
    kind: str
    about: About
    about_id: UUID
    changed: list[str]


class ActivityFeed(Reader):
    """Also takes the comments of a task or file along when it moves to another project, and
    removes them once it is gone for good."""

    name = "collaboration.activity"
    topics = ("work.events", "collab.events", "file.events")
    module = Module.COLLABORATION
    runtime: Runtime

    async def handle(self, tx: Tx, event: Envelope) -> None:
        if event.type == "work.task.moved":
            # It can have moved on since, so what counts is where it is now
            task_id = UUID(event.subject)
            place = (await places_of(self.runtime, event.orgid, [task_id])).get(task_id)
            if place:
                await comments.move(tx, "task", [task_id], place)
        if event.type == FILE_MOVED.name:
            file_id = UUID(event.subject)
            at = (await file_facts(self.runtime, event.orgid, [file_id])).get(file_id)
            if at:
                await comments.move(tx, "file", [file_id], at.project_id)
        if event.type in _GONE:
            await comments.purge(tx, _GONE[event.type], UUID(event.subject))
        if event.type in (TASK_PURGED.name, PROJECT_PURGED.name):
            await tx.run(
                "DELETE FROM collaboration.activity WHERE org_id = :org AND project_id = :p"
                " AND (:all OR (about = 'task' AND about_id = :id))",
                org=event.orgid, p=UUID(event.partitionkey), id=UUID(event.subject),
                all=event.type == PROJECT_PURGED.name,
            )  # fmt: skip
        # A receipt is only for some
        if event.type not in SHOWN or event.data.get("receipt"):
            return
        changed = [c for c in event.data.get("changed", ()) if c not in _SILENT]
        if event.type == APPROVAL_DECIDED.name:
            changed = [event.data["standing"]]
        if event.type.endswith(".changed") and not changed and event.type != "work.plan.changed":
            return
        topic, about = SHOWN[event.type]
        about_id = UUID(event.subject)
        if "about" in event.data:
            about, about_id = event.data["about"], UUID(event.data["about_id"])
        elif about == "project":
            about_id = UUID(event.partitionkey)
        await tx.run(
            "INSERT INTO collaboration.activity (org_id, event_id, project_id, at, actor_id, topic,"
            "   kind, about, about_id, changed)"
            " VALUES (:org, :id, :p, CAST(:at AS timestamptz), :who, :topic, :kind, :about,"
            "   :about_id, :changed) ON CONFLICT DO NOTHING",
            org=event.orgid, id=event.id, p=UUID(event.partitionkey), at=event.time,
            who=event.actorid or event.data.get("uploaded_by"), topic=topic, kind=event.type,
            about=about, about_id=about_id, changed=changed,
        )  # fmt: skip


async def of_project(
    tx: Tx, project_id: UUID, *, person: UUID | None, topic: Topic | None, limit: int,
    before: tuple[datetime, UUID] | None,
) -> list[Happening]:  # fmt: skip
    where = {
        "person": "AND actor_id = :person" if person else "",
        "topic": "AND topic = :topic" if topic else "",
        "before": "AND (at, event_id) < (:at, CAST(:id AS uuid))" if before else "",
    }
    values: dict[str, Any] = {}
    if person:
        values["person"] = person
    if topic:
        values["topic"] = topic
    if before:
        values["at"], values["id"] = before
    rows = await tx.all(
        "SELECT event_id AS id, project_id, at, actor_id, topic, kind, about, about_id, changed"  # noqa: S608
        " FROM collaboration.activity WHERE org_id = :org AND project_id = :p"
        f" {where['person']} {where['topic']} {where['before']}"
        " ORDER BY at DESC, event_id DESC LIMIT :limit",
        org=org_of(tx), p=project_id, limit=limit, **values,
    )  # fmt: skip
    return [Happening.model_validate(r, from_attributes=True) for r in rows]


async def newest(tx: Tx, projects: Sequence[UUID], limit: int) -> list[Happening]:
    """Over several projects at once. Ask only about those the person may see."""
    rows = await tx.all(
        "SELECT a.* FROM unnest(CAST(:projects AS uuid[])) AS p(id),"
        " LATERAL (SELECT event_id AS id, project_id, at, actor_id, topic, kind, about, about_id,"
        "    changed FROM collaboration.activity"
        "   WHERE org_id = :org AND project_id = p.id ORDER BY at DESC, event_id DESC"
        "   LIMIT :limit) a ORDER BY a.at DESC, a.id DESC LIMIT :limit",
        org=org_of(tx), projects=list(projects), limit=limit,
    )  # fmt: skip
    return [Happening.model_validate(r, from_attributes=True) for r in rows]
