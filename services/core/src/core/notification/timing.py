"""When someone is written to: on their own clock, outside their quiet hours."""

from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

from pydantic import BaseModel

# What belongs together arrives within this time and becomes one notice
TOGETHER = timedelta(minutes=5)
# On the person's clock, to hear of what is due
MORNING = time(8)


class Clock(BaseModel):
    """`quiet_from` after `quiet_to` means over midnight."""

    zone: str = "UTC"
    quiet_from: time | None = None
    quiet_to: time | None = None
    digest_at: time | None = None


def next_time(after: datetime, at: time, zone: str) -> datetime:
    """The first moment later than `after` when the clock there shows `at`. A time that the clocks
    skip in spring is taken an hour later."""
    here = after.astimezone(ZoneInfo(zone))
    day = here.date()
    while True:
        found = datetime.combine(day, at, ZoneInfo(zone)).astimezone(UTC)
        if found > after:
            return found
        day += timedelta(days=1)


def is_quiet(at: datetime, clock: Clock) -> bool:
    start, end = clock.quiet_from, clock.quiet_to
    if start is None or end is None or start == end:
        return False
    shown = at.astimezone(ZoneInfo(clock.zone)).time()
    return start <= shown < end if start < end else shown >= start or shown < end


# So that what happens in one go is pushed as one
PUSH_SOON = timedelta(seconds=10)
# What joins a notice that was pushed already
PUSH_MORE = timedelta(minutes=1)


def push_at(at: datetime, clock: Clock, after: timedelta = PUSH_SOON) -> datetime:
    """At once, except in quiet hours. The daily email changes nothing about it."""
    ready = at + after
    if clock.quiet_to is not None and is_quiet(ready, clock):
        return next_time(ready, clock.quiet_to, clock.zone)
    return ready


def email_at(first: datetime, clock: Clock) -> datetime:
    """For a notice that began at `first`."""
    ready = first + TOGETHER
    if clock.digest_at is not None:
        # They chose this very time, so quiet hours do not move it
        return next_time(ready, clock.digest_at, clock.zone)
    if clock.quiet_to is not None and is_quiet(ready, clock):
        return next_time(ready, clock.quiet_to, clock.zone)
    return ready
