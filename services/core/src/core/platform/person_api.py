"""A copy of what Stratum holds about a person (CMP-2)."""

import json
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Response

from core.ai import public as ai
from core.collaboration import public as collaboration
from core.file import public as file
from core.identity.public import Recently, account_copy, ensure_strong
from core.kit.limits import Rule
from core.kit.runtime import Run
from core.notification import public as notification
from core.time_budget import public as time_budget
from core.work import public as work

router = APIRouter(prefix="/v1/me", tags=["account"])

COPIES = Rule("own-copy", 10, 3600)

ABOUT = (
    "This is what Stratum holds about you, and what you wrote or entered yourself. Times are in"
    " UTC. Names and titles that others wrote belong to the organization, so you find their ids"
    " here. What else an organization keeps about you, such as rates, approvals and its audit log,"
    " is for that organization to give you. Ask its administrators."
)


@router.get("/copy", operation_id="copyMyData", response_class=Response,
            responses={200: {"content": {"application/json": {}}}})  # fmt: skip
async def copy(me: Recently, run: Run) -> Response:
    """Organizations that ask for more before they open, such as their own sign-in, are only
    named."""
    await ensure_strong(run, me)
    await run.limits.hit(COPIES, str(me.user.id))
    account, belongs = await account_copy(run, me)
    organizations: list[dict[str, Any]] = []
    for org in belongs:
        found: dict[str, Any] = {"id": org.id, "name": org.name, "role": org.role}
        if org.need:
            found["left_out"] = "Open this organization first, then make a new copy"
        else:
            for module in (work, time_budget, collaboration, file, notification, ai):
                found |= await module.about_person(run, org.id, me.user.id)
        organizations.append(found)
    whole = {"about": ABOUT, "made_at": datetime.now(UTC)} | account
    return Response(
        json.dumps(whole | {"organizations": organizations}, default=str, ensure_ascii=False,
                   indent=1),
        media_type="application/json",
        headers={
            "Content-Disposition": 'attachment; filename="stratum-my-data.json"',
            "Cache-Control": "no-store",
        },
    )  # fmt: skip
