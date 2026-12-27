"""The events the collaboration module publishes. Ids only, never what was said."""

from uuid import UUID

from pydantic import Field

from core.collaboration.base import About, Audience
from core.kit import events
from core.kit.events import EventData


class CommentData(EventData):
    about: About
    about_id: UUID
    # The comment that began the thread, which can be this one
    thread: UUID
    audience: Audience
    # Who is named in it for the first time, and may read it
    mentioned: list[UUID] = Field(default=[])


COMMENT_ADDED = events.define("collab.comment.added", "collab.events", CommentData)
COMMENT_CHANGED = events.define("collab.comment.changed", "collab.events", CommentData)
COMMENT_DELETED = events.define("collab.comment.deleted", "collab.events", CommentData)
