from typing import Annotated

from fastapi import APIRouter, Cookie, Response
from pydantic import BaseModel, Field

from core.identity import service
from core.identity.public import SESSION_COOKIE, CurrentUser, InOrg
from core.identity.service import Member, Organization, User
from core.kit.api import Body
from core.kit.config import settings
from core.kit.errors import Problem, not_found
from core.kit.runtime import Run

router = APIRouter(tags=["identity"])


class SignIn(Body):
    email: str = Field(max_length=320)
    password: str = Field(max_length=1024)


class Me(BaseModel):
    user: User
    organizations: list[Organization]


@router.post("/v1/auth/dev-sign-in", status_code=204, operation_id="devSignIn")
async def dev_sign_in(body: SignIn, response: Response, run: Run) -> None:
    """Password only, for development. Phase 1 replaces it."""
    if not settings().dev_sign_in:
        raise not_found()
    token = await service.sign_in_with_password(run.db, body.email, body.password)
    if token is None:
        raise Problem(401, "wrong_credentials", "The email or password is not right")
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=int(service.SESSION_LENGTH.total_seconds()),
        httponly=True,
        secure=settings().secure_cookies,
        samesite="lax",
    )


@router.post("/v1/auth/sign-out", status_code=204, operation_id="signOut")
async def sign_out(
    response: Response, run: Run, session: Annotated[str | None, Cookie()] = None
) -> None:
    if session:
        await service.end_session(run.db, session)
    response.delete_cookie(SESSION_COOKIE)


@router.get("/v1/me", operation_id="getMe")
async def me(user: CurrentUser, run: Run) -> Me:
    return Me(user=user, organizations=await service.organizations_of(run.db, user.id))


@router.get("/v1/orgs/{org_id}/members", operation_id="listMembers")
async def list_members(org: InOrg, run: Run) -> list[Member]:
    await run.authz.require_read(org.user_id, "can_list_people", f"organization:{org.org_id}")
    return await service.members(run.db, org.org_id, org.user_id)
