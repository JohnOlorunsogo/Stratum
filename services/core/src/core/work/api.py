"""Everything the work module answers."""

from fastapi import APIRouter

from core.work import projects_api, tasks_api

router = APIRouter(prefix="/v1/orgs/{org_id}", tags=["work"])
for part in (projects_api, tasks_api):
    router.include_router(part.router)
