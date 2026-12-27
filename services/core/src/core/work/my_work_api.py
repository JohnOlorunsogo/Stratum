from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel

from core.identity.public import InOrg, roles_of, teams_of
from core.kit.api import Limit, Page, decode_cursor, encode_cursor
from core.kit.errors import not_found
from core.kit.runtime import Run
from core.work import leaving, my_work
from core.work.base import work
from core.work.members_api import administrator
from core.work.my_work import Place, WorkItem

router = APIRouter()


class OpenTasks(BaseModel):
    count: int


@router.get("/my-work", operation_id="listMyWork")
async def list_my_work(
    org: InOrg, run: Run, limit: Limit = 50, cursor: str | None = None, needs_owner: bool = False
) -> Page[WorkItem]:
    """Open tasks the caller owns or helps with, the most urgent first. With `needs_owner`, those
    nobody owns in the projects they lead or manage."""
    start = decode_cursor(cursor, (my_work.due, my_work.priority, UUID)) if cursor else None
    after: Place | None = (start[0], start[1], start[2]) if start else None
    teams = await teams_of(run, org.org_id, org.user_id)
    action = "can_edit_any_task" if needs_owner else "can_view_internal"
    items: list[WorkItem] = []
    while True:
        async with work(run, org) as tx:
            found = await my_work.candidates(
                tx, needs_owner=needs_owner, teams=teams, open_too=org.role != "guest",
                after=after, limit=limit + 1,
            )  # fmt: skip
        projects = sorted({f"project:{t.project_id}" for t in found})
        seen = await run.authz.which(org.user_id, action, projects)
        items += [t for t in found if f"project:{t.project_id}" in seen]
        # The database and the engine nearly always agree, so this ends on the first round
        if len(found) <= limit or len(items) > limit:
            break
        after = my_work.place(found[-1])
    page = items[:limit]
    more = len(items) > limit
    return Page(items=page, next_cursor=encode_cursor(*my_work.place(page[-1])) if more else None)


@router.get("/members/{user_id}/open-tasks", operation_id="countOpenTasks")
async def count_open_tasks(user_id: UUID, org: InOrg, run: Run) -> OpenTasks:
    """What someone would leave behind. For administrators, and for oneself. Counts tasks in
    private projects too, without saying which."""
    if user_id != org.user_id:
        await administrator(run, org)
    if user_id not in await roles_of(run, org.org_id, [user_id]):
        raise not_found()
    async with work(run, org) as tx:
        return OpenTasks(count=await leaving.open_tasks(tx, user_id))
