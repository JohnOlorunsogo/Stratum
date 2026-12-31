"""Something to ask of AI, for tests. It is as strict as a real one, and needs nothing but a name.

`python -m tests.ai_features` is the real AI worker, with this open.
"""

import asyncio
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel

from core import ai_worker
from core.ai.features import FEATURES, Feature, Lookup, Scope
from core.ai.talk import Tool
from core.identity.public import OrgContext
from core.kit.errors import not_found
from core.kit.runtime import Runtime
from core.work import members
from core.work.public import project_facts, task_facts


class Look(BaseModel):
    what: Literal["name", "code"]


class Task(BaseModel):
    id: UUID


class Note(BaseModel):
    title: str
    kind: Literal["good", "bad"]


async def _may(run: Runtime, org: OrgContext, project_id: UUID) -> None:
    await members.require_lead(run, org, project_id)


async def _prepare(scope: Scope) -> str:
    found = await project_facts(scope.run, scope.org.org_id, [scope.project_id])
    return f"Write a note about {found[scope.project_id].name}."


async def _look(scope: Scope, wanted: Look) -> str:
    found = await project_facts(scope.run, scope.org.org_id, [scope.project_id])
    return str(getattr(found[scope.project_id], wanted.what))


async def _task(scope: Scope, wanted: Task) -> str:
    found: Any = (await task_facts(scope.run, scope.org.org_id, [wanted.id])).get(wanted.id)
    if found is None or found.project_id != scope.project_id:
        raise not_found()
    return str(found.title)


TRY_OUT = Feature(
    name="try_out",
    needs="full",
    rules="You write one note.",
    may=_may,
    prepare=_prepare,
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
