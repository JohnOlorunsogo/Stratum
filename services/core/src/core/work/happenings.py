"""The events the work module publishes."""

from core.kit import events
from core.kit.events import EventData

PROJECT_CREATED = events.define("work.project.created", "work.events", EventData)
MEMBERS_CHANGED = events.define("work.project.members_changed", "work.events", EventData)
TASK_CREATED = events.define("work.task.created", "work.events", EventData)
TASK_CHANGED = events.define("work.task.changed", "work.events", EventData)
