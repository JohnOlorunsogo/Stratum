"""Something to ask of AI, for tests. It is as strict as a real one, and needs nothing but a name.

`python -m tests.ai_features` is the real AI worker, with this open.
"""

import asyncio
from collections.abc import Collection
from typing import Literal
from uuid import UUID

from pydantic import BaseModel

from core import ai_worker
from core.ai.facts import Fact, Sentence, Source
from core.ai.features import Brief, Feature, Lookup, Scope
from core.ai.offer import FEATURES
from core.ai.talk import Tool
from core.identity.public import OrgContext
from core.kit.errors import not_found
from core.kit.runtime import Runtime
from core.work import members
from core.work.public import TaskFacts, project_facts, task_facts


class Look(BaseModel):
    what: Literal["name", "code"]


class Task(BaseModel):
    id: UUID


class Note(BaseModel):
    title: Sentence
    more: list[Sentence]


async def _may(run: Runtime, org: OrgContext, project_id: UUID) -> None:
    await members.require_lead(run, org, project_id)


async def _of_project(scope: Scope, what: Literal["name", "code"]) -> Fact:
    found = await project_facts(scope.run, scope.org.org_id, [scope.project_id])
    if scope.project_id not in found:
        raise not_found()
    value = getattr(found[scope.project_id], what)
    return Fact(
        kind="project", of=scope.project_id, says=f"The {what} of the project is {{{what}}}.",
        values={what: value},
    )  # fmt: skip


async def _prepare(scope: Scope) -> Brief:
    return Brief("Write a note about this project.", [await _of_project(scope, "name")])


async def _look(scope: Scope, wanted: Look) -> list[Fact]:
    return [await _of_project(scope, wanted.what)]


async def _here(scope: Scope, ids: Collection[UUID]) -> list[TaskFacts]:
    found = await task_facts(scope.run, scope.org.org_id, ids)
    return [t for t in found.values() if t.project_id == scope.project_id]


async def _task(scope: Scope, wanted: Task) -> list[Fact]:
    return [
        Fact(
            kind="task", of=t.id, says="There is a task {title}, number {number}.",
            values={"title": t.title, "number": str(t.number)},
        )
        for t in await _here(scope, [wanted.id])
    ]  # fmt: skip


async def _sees(scope: Scope, sources: Collection[Source]) -> set[Source]:
    tasks = await _here(scope, [s.id for s in sources if s.kind == "task"])
    return {Source("task", t.id) for t in tasks} | {
        s for s in sources if s == Source("project", scope.project_id)
    }


TRY_OUT = Feature(
    name="try_out",
    needs="full",
    rules="You write one note.",
    may=_may,
    prepare=_prepare,
    sees=_sees,
    shape=Note,
    answer_tokens=1000,
    all_tokens=50_000,
    lookups=(
        Lookup(Tool("look", "Says the name or the code of the project", Look), _look),
        Lookup(Tool("read_task", "Reads one task", Task), _task),
    ),
)

if __name__ == "__main__":
    FEATURES[TRY_OUT.name] = TRY_OUT
    asyncio.run(ai_worker.main())
