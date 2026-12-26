from fastapi import APIRouter

from core.identity import auth_api, me_api, orgs_api

router = APIRouter()
for part in (auth_api, me_api, orgs_api):
    router.include_router(part.router)
