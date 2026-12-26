"""The events the work module publishes."""

from core.kit import events
from core.kit.events import EventData

PROJECT_CREATED = events.define("work.project.created", "work.events", EventData)
PROJECT_CHANGED = events.define("work.project.changed", "work.events", EventData)
MEMBERS_CHANGED = events.define("work.project.members_changed", "work.events", EventData)
TASK_CREATED = events.define("work.task.created", "work.events", EventData)
TASK_CHANGED = events.define("work.task.changed", "work.events", EventData)
TASK_TRASHED = events.define("work.task.trashed", "work.events", EventData)
TASK_RESTORED = events.define("work.task.restored", "work.events", EventData)
CLIENT_CHANGED = events.define("work.client.changed", "work.events", EventData)
