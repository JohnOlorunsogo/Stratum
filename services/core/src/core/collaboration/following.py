"""Takes back what clients cannot decide any more, because it changed or they cannot see it."""

from uuid import UUID

from core.collaboration import approvals
from core.collaboration.approvals import Approval
from core.collaboration.base import Matter
from core.file.public import is_shared
from core.kit.db import Module, Tx
from core.kit.events import Envelope, Reader
from core.kit.runtime import Runtime
from core.work.public import PROJECT_PURGED, task_facts


async def still_stands(run: Runtime, org_id: UUID, approval: Approval) -> bool:
    """Whether what the open round is about is still shown to the clients of its project, and is
    still what they were asked: a milestone by another name or date is another question."""
    this = approval.open
    if this is None:
        return False
    if approval.about == "file":
        return await is_shared(
            run, org_id, approval.about_id, this.file_version or 0, approval.project_id
        )
    task = (await task_facts(run, org_id, [approval.about_id])).get(approval.about_id)
    return bool(
        task and task.project_id == approval.project_id and task.client_visible and task.milestone
        and not task.cancelled and (task.title, task.due_on) == (this.title, this.due_on)
    )  # fmt: skip


# After these, something may not be shown to clients any more
_AFTER: dict[str, Matter] = {
    "work.task.changed": "task", "work.task.moved": "task", "work.task.trashed": "task",
    "file.file.changed": "file", "file.file.moved": "file", "file.file.deleted": "file",
}  # fmt: skip


class ApprovalsFollow(Reader):
    name = "collaboration.approvals"
    topics = ("work.events", "file.events")
    module = Module.COLLABORATION
    runtime: Runtime

    async def handle(self, tx: Tx, event: Envelope) -> None:
        if event.type == PROJECT_PURGED.name:
            await approvals.purge(tx, UUID(event.subject))
        matter = _AFTER.get(event.type)
        if matter is None:
            return
        changed = set(event.data.get("changed", ()))
        if event.type.endswith(".changed") and changed.isdisjoint(
            {"client_visible", "milestone", "project_id", "shared", "title", "due_on", "status_id"}
        ):
            return
        for found in await approvals.about(tx, matter, UUID(event.subject)):
            if found.open and not await still_stands(self.runtime, event.orgid, found):
                await approvals.withdraw(tx, found.id)
