"""The events the work module publishes."""

from uuid import UUID

from pydantic import Field

from core.kit import events
from core.kit.events import EventData


class TaskData(EventData):
    # The owner and helpers, before and after, and those of tasks that wait for this one: whose own
    # list of work this may change
    people: list[UUID] = Field(default=[])
    # Those of them who got it with this very change, as its owner or as a helper
    given_to: list[UUID] = Field(default=[])


PROJECT_CREATED = events.define("work.project.created", "work.events", EventData)
PROJECT_CHANGED = events.define("work.project.changed", "work.events", EventData)
MEMBERS_CHANGED = events.define("work.project.members_changed", "work.events", EventData)
TASK_CREATED = events.define("work.task.created", "work.events", TaskData)
TASK_CHANGED = events.define("work.task.changed", "work.events", TaskData)
# To another project. Told to the one it left; the other hears of a changed task
TASK_MOVED = events.define("work.task.moved", "work.events", TaskData)
TASK_TRASHED = events.define("work.task.trashed", "work.events", TaskData)
TASK_RESTORED = events.define("work.task.restored", "work.events", TaskData)
# For good, 30 days after it was deleted. All that others keep about it has to go too
TASK_PURGED = events.define("work.task.purged", "work.events", EventData)
PROJECT_PURGED = events.define("work.project.purged", "work.events", EventData)
# Dependencies or the baseline: what belongs to the plan and to no one task
PLAN_CHANGED = events.define("work.plan.changed", "work.events", TaskData)
CLIENT_CHANGED = events.define("work.client.changed", "work.events", EventData)
