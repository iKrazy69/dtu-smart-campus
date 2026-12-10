"""Time helpers. Everything is stored in UTC; tenants convert to local time for display."""

from datetime import UTC, datetime


def utcnow() -> datetime:
    return datetime.now(UTC)
