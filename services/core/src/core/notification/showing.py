"""Notices with their names, for the screen and for email. Only what the person may see now."""

import asyncio
from collections.abc import Collection, Sequence
from datetime import date
from typing import NamedTuple
from uuid import UUID

from pydantic import BaseModel

from core.file.public import file_facts, shared_files
from core.identity.public import names
from core.kit.runtime import Runtime
from core.notification.notices import Notice
from core.time_budget.public import sheet_facts
from core.work.public import client_items, project_facts, task_facts


class Subject(BaseModel):
    """One of the things a notice is about. Without a title when it is gone from its project."""

    id: UUID
    title: str | None
    number: int | None = None
    # Of a task, as it is now
    status: str | None = None
    due_on: date | None = None
    # Of a timesheet: its week, and whose it is
    week_on: date | None = None
    person: str | None = None


class NoticeView(Notice):
    project: str
    project_code: str
    # Who did it, the first of them first. Empty for what happened by itself
    actors: list[str]
    subjects: list[Subject]
    # They are the client of the project, so it opens in the portal
    portal: bool


class Seen(NamedTuple):
    """Projects someone sees from inside, and those they see as their client."""

    inside: set[UUID]
    portal: set[UUID]


async def visible(run: Runtime, user_id: UUID, projects: Collection[UUID]) -> Seen:
    if not projects:
        return Seen(set(), set())
    asked = [f"project:{p}" for p in sorted(projects)]
    inside, all_ = [
        {UUID(o.removeprefix("project:")) for o in found}
        for found in await asyncio.gather(
            run.authz.which(user_id, "can_view_internal", asked),
            run.authz.which(user_id, "can_view", asked),
        )
    ]
    return Seen(inside, all_ - inside)


async def shown_to_clients(
    run: Runtime, org_id: UUID, projects: Collection[UUID]
) -> dict[tuple[UUID, UUID], str]:
    """What clients see of these projects, by its name there."""
    out: dict[tuple[UUID, UUID], str] = {}
    for p in projects:
        items, files = await asyncio.gather(
            client_items(run, org_id, p), shared_files(run, org_id, p)
        )
        out |= {(p, i.id): i.title for i in items}
        out |= {(p, f.newest.id): f.newest.name for f in files}
    return out


async def views(
    run: Runtime, org_id: UUID, user_id: UUID, found: Sequence[Notice]
) -> list[NoticeView]:
    def about(kind: str) -> set[UUID]:
        return {i for n in found if n.about == kind for i in n.about_ids}

    seen = await visible(run, user_id, {n.project_id for n in found})
    # Clients are only ever told these, whatever became of someone's role since
    found = [
        n for n in found
        if n.project_id not in seen.portal or n.kind in ("client", "commented", "mentioned")
    ]  # fmt: skip
    projects, tasks, files, sheets, shown = await asyncio.gather(
        project_facts(run, org_id, seen.inside | seen.portal),
        task_facts(run, org_id, about("task")),
        file_facts(run, org_id, about("file")),
        sheet_facts(run, org_id, about("timesheet")),
        shown_to_clients(run, org_id, {n.project_id for n in found if n.project_id in seen.portal}),
    )
    # The hours of others are only for who approves them
    approves = {
        UUID(o.removeprefix("project:"))
        for o in await run.authz.which(
            user_id, "can_approve_time", [f"project:{s.project_id}" for s in sheets.values()]
        )
    } if sheets else set()  # fmt: skip
    sheets = {i: s for i, s in sheets.items() if s.user_id == user_id or s.project_id in approves}
    people = await names(
        run, org_id,
        {a for n in found for a in n.actor_ids} | {s.user_id for s in sheets.values()},
    )  # fmt: skip

    def subject(n: Notice, i: UUID) -> Subject:
        if n.about == "project":
            return Subject(id=i, title=projects[n.project_id].name)
        if n.project_id in seen.portal:
            return Subject(id=i, title=shown.get((n.project_id, i)))
        if n.about == "timesheet":
            sheet = sheets.get(i)
            if sheet is None:
                return Subject(id=i, title=None)
            person = people.get(sheet.user_id, "")
            return Subject(id=i, title=person, week_on=sheet.week_on, person=person)
        # It may have moved to a project this person does not know of
        if n.about == "file":
            file = files.get(i)
            return Subject(
                id=i, title=file.name if file and file.project_id == n.project_id else None
            )
        task = tasks.get(i)
        if task is None or task.project_id != n.project_id:
            return Subject(id=i, title=None)
        return Subject(
            id=i, title=task.title, number=task.number, status=task.status, due_on=task.due_on
        )

    return [
        NoticeView(
            **n.model_dump(), project=projects[n.project_id].name,
            project_code="" if n.project_id in seen.portal else projects[n.project_id].code,
            portal=n.project_id in seen.portal,
            actors=[people[a] for a in n.actor_ids if a in people],
            subjects=[subject(n, i) for i in n.about_ids],
        )
        for n in found
        if n.project_id in projects
    ]  # fmt: skip
