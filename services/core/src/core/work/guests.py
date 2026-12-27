"""Puts someone who took up an invitation on the project it was for."""

from uuid import UUID

from core.identity.public import GUEST_JOINED, roles_of, teams_of
from core.kit.db import Module, Tx
from core.kit.events import Envelope, Reader
from core.kit.runtime import Runtime
from core.work import members


class GuestPlaces(Reader):
    """They come to see what is shared with clients there, and nothing else."""

    name = "work.guests"
    topics = ("identity.events",)
    module = Module.WORK
    runtime: Runtime

    async def handle(self, tx: Tx, event: Envelope) -> None:
        if event.type != GUEST_JOINED.name:
            return
        who, project_id = UUID(event.subject), UUID(event.data["project_id"])
        # Gone again already, or someone who works here and has no need of it
        if (await roles_of(self.runtime, event.orgid, [who])).get(who) != "guest":
            return
        # Also in the trash, so they are there if it comes back
        if not await tx.run(
            "SELECT FROM work.project WHERE org_id = :org AND id = :p FOR NO KEY UPDATE",
            org=event.orgid, p=project_id,
        ):  # fmt: skip
            return
        by = UUID(event.data["invited_by"])
        if not await members.leads(
            tx, project_id, by, await teams_of(self.runtime, event.orgid, by)
        ):
            return
        if any(m.principal_id == who for m in await members.rows(tx, project_id)):
            return
        await members.add(tx, self.runtime.authz, project_id, who, "client")
