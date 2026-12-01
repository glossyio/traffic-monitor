"""The daylight window: 10:00 to 14:00 local time, read from the wall clock in a time zone."""

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from tm_control.modules.pictures import window

ZONE = "America/Los_Angeles"


def at(hour: int, minute: int = 0, second: int = 0) -> datetime:
    return datetime(2026, 6, 10, hour, minute, second, tzinfo=ZoneInfo(ZONE))


@pytest.mark.parametrize("time, expected", [
    ((9, 59, 59), False),
    ((10, 0, 0), True),
    ((13, 59, 59), True),
    ((14, 0, 0), False),
])
def test_inside(time, expected):
    assert window.inside(at(*time)) is expected


@pytest.mark.parametrize("time, expected", [
    ((13, 54, 59), False),
    ((13, 55, 0), True),
    ((13, 59, 0), True),
])
def test_last_try(time, expected):
    assert window.last_try(at(*time), 300.0) is expected


def test_local_in_a_zone_and_across_a_dst_change():
    # Daylight saving time starts on 2026-03-08 at 02:00 in Los Angeles: 18:00 UTC is 10:00 the day before, 11:00 after.
    before = datetime(2026, 3, 7, 18, 0, tzinfo=ZoneInfo("UTC")).timestamp()
    after = datetime(2026, 3, 8, 18, 0, tzinfo=ZoneInfo("UTC")).timestamp()
    assert (window.local(before, ZONE).hour, window.local(after, ZONE).hour) == (10, 11)
    assert window.inside(window.local(before, ZONE)) and window.inside(window.local(after, ZONE))
    assert window.local(before, ZONE).date().isoformat() == "2026-03-07"
    assert window.local(before, "Asia/Tokyo").hour == 3


@pytest.mark.parametrize("zone", [None, "", "Nowhere/At_All", "America", "../etc/passwd", "/etc/localtime"])
def test_an_unknown_zone_is_none(zone):
    assert window.local(0.0, zone) is None


@pytest.mark.parametrize("start, end, expected", [
    ((13, 0), (13, 59), False),
    ((13, 0), (14, 0), True),  # 14:00 itself is in
    ((14, 0), (16, 0), False),  # but not at the start
    ((21, 0), (9, 59), False),  # overnight, to the next day
    ((21, 0), (15, 0), True),
])
def test_closed_between(start, end, expected):
    first = at(*start)
    last = at(*end) if end > start else at(*end).replace(day=11)
    assert window.closed_between(first, last) is expected


def test_closed_between_across_many_days():
    assert window.closed_between(at(15), at(15).replace(month=9)) is True
