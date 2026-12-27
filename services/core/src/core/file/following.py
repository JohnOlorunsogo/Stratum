"""Files go along with their task: to another project, and out of existence."""

from uuid import UUID

from core.collaboration.public import files_on_record
from core.file import files
from core.kit.db import Module, Tx
from core.kit.events import Envelope, Reader
from core.kit.runtime import Runtime
from core.work.public import PROJECT_PURGED, TASK_PURGED, places_of


class FilesOfTasks(Reader):
    name = "file.tasks"
    topics = ("work.events",)
    module = Module.FILE
    runtime: Runtime

    async def handle(self, tx: Tx, event: Envelope) -> None:
        if event.type == PROJECT_PURGED.name:
            await files.purge(tx, UUID(event.subject), "library")
        if event.type == TASK_PURGED.name:
            going = await files.of_task(tx, UUID(event.subject))
            kept = await files_on_record(self.runtime, event.orgid, going)
            for file_id in going:
                if file_id in kept:
                    await files.loosen(tx, file_id)
                else:
                    await files.delete(tx, file_id, any_file=True)
        if event.type != "work.task.moved":
            return
        # It can have moved on since, so what counts is where it is now
        task_id = UUID(event.subject)
        place = (await places_of(self.runtime, event.orgid, [task_id])).get(task_id)
        if place:
            await files.move(tx, task_id, place)
