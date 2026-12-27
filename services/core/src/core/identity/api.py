from fastapi import APIRouter

from core.identity import api_keys_api, auth_api, me_api, orgs_api, phones, sso_api, teams_api

router = APIRouter()
# First sso_api: its callback has an address that auth_api would take for a provider
for part in (sso_api, auth_api, me_api, orgs_api, phones, teams_api, api_keys_api):
    router.include_router(part.router)
