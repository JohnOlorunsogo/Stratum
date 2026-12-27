"""When someone is written to."""

from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

from hypothesis import given
from hypothesis import strategies as st

from core.notification.timing import TOGETHER, Clock, email_at, is_quiet, next_time

zones = st.sampled_from(["UTC", "Europe/Berlin", "America/New_York", "Asia/Kolkata",
                         "Australia/Lord_Howe", "Pacific/Apia"])  # fmt: skip
moments = st.datetimes(datetime(2026, 1, 1), datetime(2028, 1, 1), timezones=st.just(UTC))
clock_times = st.times().map(lambda t: t.replace(second=0, microsecond=0))


@given(moments, clock_times, zones)
def test_the_next_time_comes_within_about_a_day(after: datetime, at: time, zone: str) -> None:
    found = next_time(after, at, zone)
    assert after < found <= after + timedelta(hours=26)
    shown = found.astimezone(ZoneInfo(zone))
    # An hour that the clocks skip is taken an hour later at most
    late = datetime.combine(shown.date(), shown.time()) - datetime.combine(shown.date(), at)
    assert timedelta(0) <= late <= timedelta(hours=1)


@given(moments, clock_times, clock_times, zones)
def test_no_email_in_quiet_hours(first: datetime, start: time, end: time, zone: str) -> None:
    clock = Clock(zone=zone, quiet_from=start, quiet_to=end)
    at = email_at(first, clock)
    assert at >= first + TOGETHER
    assert not is_quiet(at, clock)


def test_quiet_hours_over_midnight() -> None:
    clock = Clock(zone="Europe/Berlin", quiet_from=time(20), quiet_to=time(7))
    evening = datetime(2026, 3, 10, 19, 30, tzinfo=UTC)
    assert email_at(evening, clock) == datetime(2026, 3, 11, 6, tzinfo=UTC)
    noon = datetime(2026, 3, 10, 11, tzinfo=UTC)
    assert email_at(noon, clock) == noon + TOGETHER


def test_a_digest_comes_at_its_time_even_in_quiet_hours() -> None:
    clock = Clock(zone="Asia/Kolkata", quiet_from=time(18), quiet_to=time(9), digest_at=time(8))
    noon = datetime(2026, 3, 10, 6, 30, tzinfo=UTC)
    assert email_at(noon, clock) == datetime(2026, 3, 11, 2, 30, tzinfo=UTC)
