"""The events the notification module publishes."""

from uuid import UUID

from core.kit import events
from core.kit.events import EventData


class NoticeData(EventData):
    # Whose list changed. Only their own screens hear of it
    people: list[UUID]


NOTICES_CHANGED = events.define("notification.notices.changed", "notification.events", NoticeData)
