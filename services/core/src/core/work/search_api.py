"""Finding things. Never says that something exists which the asker cannot open."""

from collections.abc import Awaitable, Callable
from typing import Any
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel

from core.identity.public import InOrg, OrgContext, teams_of
from core.kit.api import Limit, Page, decode_cursor, encode_cursor
from core.kit.runtime import Run, Runtime
from core.kit.search import Sought
from core.work import search
from core.work.base import work
from core.work.search import FoundProject, FoundTask, Place

router = APIRouter()


def _yes(raw: Any) -> bool:
    if not isinstance(raw, bool):
        raise ValueError
    return raw


async def _pages[T: BaseModel](
    run: Runtime, org: OrgContext, find: Callable[..., Awaitable[list[tuple[Place, T]]]],
    project: Callable[[T], UUID], q: str, limit: int, cursor: str | None,
) -> Page[T]:  # fmt: skip
    start = decode_cursor(cursor, (_yes, UUID)) if cursor else None
    after: Place | None = (start[0], start[1]) if start else None
    teams = await teams_of(run, org.org_id, org.user_id)
    shown: list[tuple[Place, T]] = []
    while True:
        async with work(run, org) as tx:
            found = await find(
                tx, q, teams=teams, open_too=org.role != "guest", after=after, limit=limit + 1
            )
        places = sorted({f"project:{project(item)}" for _, item in found})
        seen = await run.authz.which(org.user_id, "can_view_internal", places)
        shown += [f for f in found if f"project:{project(f[1])}" in seen]
        # The database and the engine nearly always agree, so this ends on the first round
        if len(found) <= limit or len(shown) > limit:
            break
        after = found[-1][0]
    more = len(shown) > limit
    return Page(
        items=[item for _, item in shown[:limit]],
        next_cursor=encode_cursor(*shown[limit - 1][0]) if more else None,
    )


@router.get("/search/projects", operation_id="searchProjects")
async def search_projects(
    q: Sought, org: InOrg, run: Run, limit: Limit = 20, cursor: str | None = None
) -> Page[FoundProject]:
    """By code, name and description. Archived ones too."""
    return await _pages(run, org, search.projects, lambda p: p.id, q, limit, cursor)


@router.get("/search/tasks", operation_id="searchTasks")
async def search_tasks(
    q: Sought, org: InOrg, run: Run, limit: Limit = 20, cursor: str | None = None
) -> Page[FoundTask]:
    """By number, title and description."""
    return await _pages(run, org, search.tasks, lambda t: t.project_id, q, limit, cursor)
