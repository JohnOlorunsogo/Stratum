"""The two links between Core and the Realtime service: a check before a screen may listen, and a
feed of what changed."""

import hmac
import json
from typing import Annotated
from uuid import UUID

import valkey.asyncio as valkey
from fastapi import APIRouter, Header
from pydantic import BaseModel
from sqlalchemy import text

from core.ai.public import RUN_CHANGED
from core.identity.public import ends_access, org_for_access
from core.kit.api import Body
from core.kit.config import settings
from core.kit.db import Module, Tx
from core.kit.errors import Problem, not_found
from core.kit.events import Envelope, Reader
from core.kit.runtime import Run
from core.notification.public import NOTICES_CHANGED
from core.work.public import last_event_number, project_ends_access

router = APIRouter(prefix="/internal/realtime", include_in_schema=False)


class ListenRequest(Body):
    # The cookie the first time, then the session it stood for: the cookie runs out in 10 minutes
    access: str | None = None
    session_id: UUID | None = None
    org_id: UUID
    # Without one, to changes in the person's own work
    project_id: UUID | None = None


class ListenAnswer(BaseModel):
    user_id: UUID
    session_id: UUID
    seq: int


@router.post("/authorize")
async def authorize(
    body: ListenRequest, run: Run, x_realtime_secret: Annotated[str, Header()] = ""
) -> ListenAnswer:
    if not hmac.compare_digest(x_realtime_secret.encode(), settings().realtime_secret.encode()):
        raise Problem(403, "wrong_secret", "Only the Realtime service may ask")
    found = await org_for_access(run, body.org_id, access=body.access, session_id=body.session_id)
    if found is None:
        raise Problem(401, "sign_in_required", "The session has ended")
    session_id, org = found
    if org is None:
        raise not_found()
    if body.project_id is None:
        # Changes to someone's own work come from many projects, so they have no common count
        return ListenAnswer(user_id=org.user_id, session_id=session_id, seq=0)
    # The feed reveals internal activity, so clients cannot listen to it
    if org.role == "guest":
        raise not_found()
    # Never from an answer of a while ago. Realtime has its own patience, and the two would add up
    # to more than the minute in which access must end
    if not await run.authz.allowed(
        org.user_id, "can_view_internal", f"project:{body.project_id}", change=True
    ):
        raise not_found()
    seq = await last_event_number(run, org.org_id, body.project_id)
    if seq is None:
        raise not_found()
    return ListenAnswer(user_id=org.user_id, session_id=session_id, seq=seq)


class RealtimeFeed(Reader):
    """Publishes to one channel per project, and one for each person whose own work it touches.
    Says what changed, never the content."""

    name = "realtime.feed"
    topics = (
        "identity.events", "work.events", "time.events", "collab.events", "file.events",
        "notification.events", "ai.events",
    )  # fmt: skip
    module = Module.PLATFORM
    bus: valkey.Valkey

    async def retry(self) -> int:
        """Screens have long since loaded what an old message would tell them. What could not be
        sent stays for a day, so that operators see it."""
        async with self._engine.begin() as conn:
            await conn.execute(
                text(
                    "UPDATE events.held SET replayed_at = now() WHERE reader = :r"
                    " AND replayed_at IS NULL AND held_at < now() - interval '1 day'"
                ),
                {"r": self.name},
            )
        return 0

    async def handle(self, tx: Tx, event: Envelope) -> None:
        about = dict(event.data)
        people = about.pop("people", [])
        raw = {
            "seq": event.sequence,
            "type": event.type,
            "subject": event.subject,
            "actor": str(event.actorid) if event.actorid else None,
            "traceparent": event.traceparent,
            **about,
        }
        if event.type in (NOTICES_CHANGED.name, RUN_CHANGED.name):
            kind = "notices.changed" if event.type == NOTICES_CHANGED.name else event.type
            for person in people:
                await self.bus.publish(
                    f"mine:{event.orgid}:{person}",
                    json.dumps(raw | {"seq": 0, "type": kind, "actor": None}),
                )
            return
        if event.type.startswith("time.") or about.get("receipt"):
            # Viewers listen here too, and hours and money are only for some: each screen asks again
            raw = {
                "seq": event.sequence, "type": "time.changed", "subject": event.partitionkey,
                "actor": None, "version": 0, "changed": [], "traceparent": event.traceparent,
            }  # fmt: skip
        message = json.dumps(raw)
        await self.bus.publish(f"events:{event.orgid}:{event.partitionkey}", message)
        # No more than that something changed: whoever still owns a task may be off its project
        own = json.dumps(
            {"seq": 0, "type": "own.changed", "subject": str(event.orgid), "actor": None,
             "version": 0, "changed": [], "traceparent": event.traceparent}
        )  # fmt: skip
        for person in people:
            await self.bus.publish(f"mine:{event.orgid}:{person}", own)
        if subject := ends_access(event) or project_ends_access(event):
            # Realtime checks the screens this may concern at once, instead of within 25 seconds
            await self.bus.publish("access", json.dumps({"subject": subject}))
