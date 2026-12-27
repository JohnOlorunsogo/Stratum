"""Names of people, projects and tasks, for records that keep only their ids."""

import asyncio
from collections.abc import Iterable
from dataclasses import dataclass
from uuid import UUID

from pydantic import BaseModel

from core.identity.public import OrgContext, names
from core.kit.runtime import Runtime
from core.work.public import ProjectFacts, TaskFacts, project_facts, task_facts


class ProjectName(BaseModel):
    id: UUID
    code: str
    name: str
    archived: bool


class TaskName(BaseModel):
    id: UUID
    number: int
    title: str


@dataclass(frozen=True)
class Names:
    """Of projects and tasks, only those the person may see now. They can have left a project that
    they once logged time on, and it can have been renamed since."""

    projects: dict[UUID, ProjectFacts]
    tasks: dict[UUID, TaskFacts]
    people: dict[UUID, str]

    def project(self, project_id: UUID) -> ProjectName | None:
        p = self.projects.get(project_id)
        return ProjectName(id=p.id, code=p.code, name=p.name, archived=p.archived) if p else None

    def task(self, task_id: UUID | None) -> TaskName | None:
        t = self.tasks.get(task_id) if task_id else None
        # A task that moved is named only to those who see where it is now
        if t is None or t.project_id not in self.projects:
            return None
        return TaskName(id=t.id, number=t.number, title=t.title)


async def look_up(
    run: Runtime, org: OrgContext, projects: Iterable[UUID],
    tasks: Iterable[UUID | None] = (), people: Iterable[UUID] = (),
) -> Names:  # fmt: skip
    found, who = await asyncio.gather(
        task_facts(run, org.org_id, {t for t in tasks if t}),
        names(run, org.org_id, set(people)),
    )
    ids = set(projects) | {t.project_id for t in found.values()}
    facts, seen = await asyncio.gather(
        project_facts(run, org.org_id, ids),
        run.authz.which(org.user_id, "can_view_internal", [f"project:{p}" for p in sorted(ids)]),
    )
    return Names({k: v for k, v in facts.items() if f"project:{k}" in seen}, found, who)
