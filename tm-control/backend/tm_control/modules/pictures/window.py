"""The daylight window: 10:00 to 14:00 local time, in which a picture the device kept outside it is taken again.

The local time comes from the wall clock, read at each look, in the place's time zone or the device clock's. Nothing
here keeps a clock or logs.
"""

from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

OPENS = 10  # local hours
CLOSES = 14


def local(wall: float, zone: str | None) -> datetime | None:
    """Unix seconds as the local time in `zone`; None for no zone or one zoneinfo doesn't know."""
    if not zone:
        return None
    try:
        where = ZoneInfo(zone)
    except (ZoneInfoNotFoundError, ValueError, TypeError, OSError):
        return None
    return datetime.fromtimestamp(wall, where)


def inside(when: datetime) -> bool:
    """From 10:00:00 up to and not including 14:00:00."""
    return OPENS <= when.hour < CLOSES


def last_try(when: datetime, retry: float) -> bool:
    """Whether the next try, `retry` seconds on, would be at or after 14:00 that day."""
    closes = when.replace(hour=CLOSES, minute=0, second=0, microsecond=0)
    return when + timedelta(seconds=retry) >= closes


def closed_between(start: datetime, end: datetime) -> bool:
    """Whether a 14:00 falls after `start` and at or before `end` (both in the same zone)."""
    closes = start.replace(hour=CLOSES, minute=0, second=0, microsecond=0)
    if closes <= start:
        closes = datetime.combine(start.date() + timedelta(days=1), time(CLOSES), start.tzinfo)
    return closes <= end
