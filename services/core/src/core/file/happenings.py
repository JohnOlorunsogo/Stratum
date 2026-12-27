"""The events the file module publishes. Ids only, never the name of a file."""

from uuid import UUID

from core.kit import events
from core.kit.events import EventData


class FileData(EventData):
    task_id: UUID | None
    # Which of its versions this is about
    number: int | None = None
    # Who uploaded it. The check that follows is done by nobody
    uploaded_by: UUID | None = None
    # A receipt is only for some of those who see the project
    receipt: bool = False


FILE_ADDED = events.define("file.version.added", "file.events", FileData)
FILE_READY = events.define("file.version.ready", "file.events", FileData)
FILE_BLOCKED = events.define("file.version.blocked", "file.events", FileData)
FILE_DRAWN = events.define("file.version.drawn", "file.events", FileData)
FILE_CHANGED = events.define("file.file.changed", "file.events", FileData)
FILE_MOVED = events.define("file.file.moved", "file.events", FileData)
FILE_DELETED = events.define("file.file.deleted", "file.events", FileData)
