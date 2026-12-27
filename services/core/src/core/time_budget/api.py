"""Everything the time and budget module answers."""

from fastapi import APIRouter

from core.time_budget import billing_api, money_api, time_api

router = APIRouter(prefix="/v1/orgs/{org_id}", tags=["time and budget"])
for part in (time_api, money_api, billing_api):
    router.include_router(part.router)
