"""The events the AI module publishes."""

from uuid import UUID

from core.kit import events
from core.kit.events import EventData


class RunData(EventData):
    # Who asked. Only their own screens hear of it
    people: list[UUID]


RUN_CHANGED = events.define("ai.run.changed", "ai.events", RunData)
