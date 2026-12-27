"""Everything the work module answers."""

from fastapi import APIRouter

from core.work import (
    bulk_api,
    clients_api,
    guests_api,
    imports_api,
    members_api,
    my_work_api,
    planning_api,
    projects_api,
    search_api,
    tasks_api,
    templates_api,
    views_api,
)

router = APIRouter(prefix="/v1/orgs/{org_id}", tags=["work"])
for part in (
    clients_api, projects_api, members_api, guests_api, tasks_api, my_work_api, views_api, bulk_api,
    imports_api, planning_api, templates_api, search_api,
):  # fmt: skip
    router.include_router(part.router)
