from fastapi import APIRouter

from core.identity import api_keys_api, auth_api, me_api, orgs_api, phones, teams_api

router = APIRouter()
for part in (auth_api, me_api, orgs_api, phones, teams_api, api_keys_api):
    router.include_router(part.router)
