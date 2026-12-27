"""Files go along with their task when it moves to another project."""

from uuid import UUID

from core.file import files
from core.kit.db import Module, Tx
from core.kit.events import Envelope, Reader
from core.kit.runtime import Runtime
from core.work.public import task_facts


class FilesOfTasks(Reader):
    name = "file.tasks"
    topics = ("work.events",)
    module = Module.FILE
    runtime: Runtime

    async def handle(self, tx: Tx, event: Envelope) -> None:
        if event.type != "work.task.moved":
            return
        # It can have moved on since, so what counts is where it is now
        task_id = UUID(event.subject)
        now = (await task_facts(self.runtime, event.orgid, [task_id])).get(task_id)
        if now:
            await files.move(tx, task_id, now.project_id)
