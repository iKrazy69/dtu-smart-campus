"""Time helpers.

Rule: every datetime in the database is UTC (timestamptz). A tenant's time zone
is only used to work out opening hours ("08:00 local") and for display.
"""

from datetime import UTC, date, datetime, time
from zoneinfo import ZoneInfo


def utcnow() -> datetime:
    return datetime.now(UTC)


def to_utc(value: datetime) -> datetime:
    """Convert an aware datetime to UTC. Naive datetimes are rejected earlier by the schemas."""
    return value.astimezone(UTC)


def zone(name: str) -> ZoneInfo:
    return ZoneInfo(name)


def local_datetime(day: date, at: time, tz: ZoneInfo) -> datetime:
    """`day` at local time `at` in zone `tz`, returned in UTC."""
    return datetime.combine(day, at, tzinfo=tz).astimezone(UTC)
