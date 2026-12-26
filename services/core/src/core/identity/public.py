"""What other modules may use: who is asking, and whether they belong to the organization."""

from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

from fastapi import Cookie, Depends

from core.identity import service
from core.identity.service import OrgRole, User
from core.kit.errors import Problem, not_found
from core.kit.logs import current_org
from core.kit.runtime import Run

SESSION_COOKIE = "session"


def _sign_in_required() -> Problem:
    return Problem(401, "sign_in_required", "Sign in to continue")


async def _user(run: Run, session: Annotated[str | None, Cookie()] = None) -> User:
    user = await service.user_for_session(run.db, session) if session else None
    if user is None:
        raise _sign_in_required()
    return user


CurrentUser = Annotated[User, Depends(_user)]


@dataclass(frozen=True)
class OrgContext:
    org_id: UUID
    user_id: UUID
    role: OrgRole


async def _org(
    org_id: UUID, run: Run, session: Annotated[str | None, Cookie()] = None
) -> OrgContext:
    found = await service.member_for_session(run.db, session, org_id) if session else None
    if found is None:
        raise _sign_in_required()
    user_id, role = found
    if role is None:
        raise not_found()
    current_org.set(org_id)
    return OrgContext(org_id, user_id, role)


InOrg = Annotated[OrgContext, Depends(_org)]


async def org_for_session(run: Run, token: str, org_id: UUID) -> OrgContext | None:
    found = await service.member_for_session(run.db, token, org_id)
    return OrgContext(org_id, found[0], found[1]) if found and found[1] else None
