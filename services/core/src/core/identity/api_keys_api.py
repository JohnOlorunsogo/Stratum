"""The API keys of an organization."""

from uuid import UUID

from fastapi import APIRouter
from pydantic import Field

from core.identity import api_keys
from core.identity.api_keys import MOST_DAYS, ApiKey, NewKey
from core.identity.auth_api import Name
from core.identity.organizations import ADMINS
from core.identity.orgs_api import ORG, inside
from core.identity.public import InOrg, Recently, Session
from core.kit.api import Body
from core.kit.runtime import Run

router = APIRouter(tags=["API keys"])


class KeyBody(Body):
    name: Name = Field(max_length=100)
    days: int = Field(ge=1, le=MOST_DAYS, description="How long it works")
    may_write: bool = False


@router.get(f"{ORG}/api-keys", operation_id="listApiKeys")
async def list_api_keys(org: InOrg, _: Session, run: Run) -> list[ApiKey]:
    """Your own. Administrators see everyone's, and where each was used last."""
    async with inside(run, org) as tx:
        return await api_keys.every(tx, all_of_them=org.role in ADMINS)


@router.post(f"{ORG}/api-keys", status_code=201, operation_id="createApiKey")
async def create_api_key(body: KeyBody, org: InOrg, me: Recently, run: Run) -> NewKey:
    """The secret is in this answer only. That is also why asking again makes another key,
    instead of repeating the answer: we would have to keep the secret for that."""
    async with inside(run, org) as tx:
        return await api_keys.create(
            tx,
            body.name,
            body.days,
            may_write=body.may_write,
            email=me.user.email,
            through_sso=not me.own,
        )


@router.delete(f"{ORG}/api-keys/{{key_id}}", status_code=204, operation_id="endApiKey")
async def end_api_key(key_id: UUID, org: InOrg, _: Session, run: Run) -> None:
    """Your own, or as an administrator anyone's. It stops working at once."""
    async with inside(run, org) as tx:
        await api_keys.end(tx, key_id, org.role)
