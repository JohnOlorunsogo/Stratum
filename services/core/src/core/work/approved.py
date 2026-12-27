"""Keeps on a milestone what the client said about it last."""

from uuid import UUID

from core.collaboration.public import standing_of
from core.kit.db import Module, Tx
from core.kit.events import Envelope, Reader
from core.kit.runtime import Runtime
from core.work import history, tell
from core.work.happenings import TASK_CHANGED
from core.work.history import Changed


class ApprovedMilestones(Reader):
    name = "work.approvals"
    topics = ("collab.events",)
    module = Module.WORK
    runtime: Runtime

    async def handle(self, tx: Tx, event: Envelope) -> None:
        if not event.type.startswith("collab.approval.") or event.data["about"] != "task":
            return
        project_id = UUID(event.partitionkey)
        # What it was asked in one project says nothing about it in another
        which = {"org": event.orgid, "id": UUID(event.data["about_id"]), "p": project_id}
        was = await tx.one(
            "SELECT approval, owner_id FROM work.task WHERE org_id = :org AND id = :id"
            " AND project_id = :p FOR NO KEY UPDATE",
            **which,
        )
        if was is None:
            return
        # As it is now. An event that was held back must not undo what came after it
        new = await standing_of(self.runtime, event.orgid, project_id, which["id"])
        if was.approval == new:
            return
        version = await tx.value(
            "UPDATE work.task SET approval = :new, version = version + 1"
            " WHERE org_id = :org AND id = :id AND project_id = :p RETURNING version",
            **which, new=new,
        )  # fmt: skip
        await tell.tasks(
            tx, TASK_CHANGED, project_id, [(which["id"], version)], changed=["approval"]
        )
        await history.note(tx, project_id, which["id"], [Changed("approval", was.approval, new)])
