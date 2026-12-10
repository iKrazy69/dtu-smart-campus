"""Opening hours and the slot grid shown in the availability calendar.

Always computed from the current database rows, never cached, so what a user
sees is what the booking engine will check.
"""

from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    AvailabilitySchedule,
    BlockedSlot,
    Booking,
    Resource,
    Tenant,
    User,
    WaitlistEntry,
)
from app.models.booking import SLOT_HOLDING_STATUSES
from app.services.policies import policy_for_resource
from app.utils.time import local_datetime, utcnow, zone


def opening_window(db: Session, resource: Resource, day: date) -> tuple[datetime, datetime] | None:
    """UTC start and end of the opening hours on local date `day`, or None if closed."""
    tz = zone(resource_timezone(db, resource))
    custom = db.get(AvailabilitySchedule, (resource.id, day.weekday()))
    if custom is not None:
        if custom.is_closed or custom.open_time is None or custom.close_time is None:
            return None
        opens, closes = custom.open_time, custom.close_time
    else:
        opens, closes = resource.opening_time, resource.closing_time
    return local_datetime(day, opens, tz), local_datetime(day, closes, tz)


def resource_timezone(db: Session, resource: Resource) -> str:
    tenant = db.get(Tenant, resource.tenant_id)
    return tenant.timezone if tenant else "UTC"


def _overlaps(a_start: datetime, a_end: datetime, b_start: datetime, b_end: datetime) -> bool:
    return a_start < b_end and b_start < a_end


def day_availability(db: Session, user: User, resource: Resource, day: date) -> dict[str, Any]:
    policy = policy_for_resource(db, resource)
    tz_name = resource_timezone(db, resource)
    window = opening_window(db, resource, day)
    result: dict[str, Any] = {
        "resource_id": resource.id,
        "date": day,
        "timezone": tz_name,
        "closed": window is None,
        "open_at": window[0] if window else None,
        "close_at": window[1] if window else None,
        "slot_minutes": policy.slot_minutes,
        "min_duration_minutes": policy.min_duration_minutes,
        "max_duration_minutes": policy.max_duration_minutes,
        "buffer_minutes": policy.buffer_minutes,
        "requires_approval": policy.requires_approval,
        "slots": [],
    }
    if window is None:
        return result

    opens, closes = window
    bookings = list(
        db.scalars(
            select(Booking).where(
                Booking.resource_id == resource.id,
                Booking.status.in_(SLOT_HOLDING_STATUSES),
                Booking.start_at < closes,
                Booking.buffer_end_at > opens,
            )
        )
    )
    blocks = list(
        db.scalars(
            select(BlockedSlot).where(
                BlockedSlot.resource_id == resource.id,
                BlockedSlot.start_at < closes,
                BlockedSlot.end_at > opens,
            )
        )
    )
    now = utcnow()
    offers = list(
        db.scalars(
            select(WaitlistEntry).where(
                WaitlistEntry.resource_id == resource.id,
                WaitlistEntry.status == "offered",
                WaitlistEntry.offer_expires_at > now,
                WaitlistEntry.user_id != user.id,
                WaitlistEntry.start_at < closes,
                WaitlistEntry.end_at > opens,
            )
        )
    )

    step = timedelta(minutes=policy.slot_minutes)
    slot_start = opens
    while slot_start + step <= closes:
        slot_end = slot_start + step
        status = "available"
        if resource.status != "active":
            status = "blocked"
        elif slot_start <= now:
            status = "past"
        elif any(_overlaps(slot_start, slot_end, b.start_at, b.end_at) for b in blocks):
            status = "blocked"
        else:
            for booking in bookings:
                if _overlaps(slot_start, slot_end, booking.start_at, booking.buffer_end_at):
                    own = booking.user_id == user.id and _overlaps(
                        slot_start, slot_end, booking.start_at, booking.end_at
                    )
                    status = "mine" if own else "booked"
                    break
            else:
                if any(_overlaps(slot_start, slot_end, o.start_at, o.end_at) for o in offers):
                    status = "held"
        result["slots"].append({"start_at": slot_start, "end_at": slot_end, "status": status})
        slot_start = slot_end
    return result
