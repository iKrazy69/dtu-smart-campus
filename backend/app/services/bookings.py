"""The booking engine.

Creating a booking happens in ONE transaction:
 1. lock the resource row (SELECT ... FOR UPDATE) so requests for the same
    resource are handled one after another,
 2. check every rule (time, hours, duration, capacity, limits, blocks, waitlist
    offers, overlaps) and give a clear error for each,
 3. insert the booking, a notification and an audit entry, and commit.
The PostgreSQL exclusion constraint is the final guarantee: if any code path
ever skips the lock, an overlapping insert still fails (SQLSTATE 23P01), and
that failure is turned into a 409 Conflict.
"""

import csv
import io
import secrets
import uuid
from collections.abc import Iterator
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.core.errors import Conflict, NotFound, UnprocessableEntity
from app.core.permissions import RoleId
from app.models import BlockedSlot, Booking, CheckIn, Resource, User, WaitlistEntry
from app.models.booking import SLOT_HOLDING_STATUSES
from app.services import audit
from app.services.availability import opening_window, resource_timezone
from app.services.notifications import notify
from app.services.policies import EffectivePolicy, policy_for_resource
from app.services.resources import managers_of
from app.services.scope import (
    can_manage,
    get_resource_in_tenant,
    is_admin,
    managed_resource_ids,
)
from app.utils.time import to_utc, utcnow, zone

ACTIVE_STATUSES = ("pending", "confirmed")
EXCLUSION_VIOLATION = "23P01"
DEADLOCK_DETECTED = "40P01"
SLOT_TAKEN = "This time slot is no longer available. Please choose another time."


def _fmt(value: datetime, tz_name: str) -> str:
    return value.astimezone(zone(tz_name)).strftime("%d %b %Y, %H:%M")


def new_checkin_token() -> str:
    return secrets.token_urlsafe(32)


# ---------------------------------------------------------------- validation


def validate_booking_times(
    db: Session,
    resource: Resource,
    policy: EffectivePolicy,
    start: datetime,
    end: datetime,
    now: datetime,
) -> None:
    """Rules that depend only on the resource, its policy and the clock (422 on failure)."""
    if end <= start:
        raise UnprocessableEntity("The end time must be after the start time")
    if start <= now:
        raise UnprocessableEntity("The start time must be in the future")
    if start > now + timedelta(days=policy.advance_booking_days):
        raise UnprocessableEntity(
            f"You can book at most {policy.advance_booking_days} days in advance"
        )
    minutes = int((end - start).total_seconds() // 60)
    if minutes < policy.min_duration_minutes:
        raise UnprocessableEntity(
            f"Bookings must be at least {policy.min_duration_minutes} minutes"
        )
    if minutes > policy.max_duration_minutes:
        raise UnprocessableEntity(f"Bookings can be at most {policy.max_duration_minutes} minutes")

    tz = zone(resource_timezone(db, resource))
    local_start, local_end = start.astimezone(tz), end.astimezone(tz)
    for moment in (local_start, local_end):
        if moment.second or moment.microsecond or moment.minute % policy.slot_minutes:
            raise UnprocessableEntity(
                f"Start and end times must be on a {policy.slot_minutes}-minute boundary"
            )
    window = opening_window(db, resource, local_start.date())
    if window is None:
        raise UnprocessableEntity("The resource is closed on that day")
    opens, closes = window
    if start < opens or end > closes:
        raise UnprocessableEntity(
            f"Bookings must be within opening hours "
            f"({opens.astimezone(tz):%H:%M}–{closes.astimezone(tz):%H:%M})"
        )


def _check_free(
    db: Session,
    resource: Resource,
    user: User,
    start: datetime,
    end: datetime,
    buffer_end: datetime,
    now: datetime,
    accepting_entry_id: uuid.UUID | None,
) -> None:
    """Rules that depend on other rows (409 on failure). Call with the resource row locked."""
    blocked = db.scalar(
        select(BlockedSlot.id).where(
            BlockedSlot.resource_id == resource.id,
            BlockedSlot.start_at < end,
            BlockedSlot.end_at > start,
        )
    )
    if blocked:
        raise Conflict("The resource is blocked during that time")

    held_query = select(WaitlistEntry.id).where(
        WaitlistEntry.resource_id == resource.id,
        WaitlistEntry.status == "offered",
        WaitlistEntry.offer_expires_at > now,
        WaitlistEntry.start_at < end,
        WaitlistEntry.end_at > start,
    )
    if accepting_entry_id is not None:
        held_query = held_query.where(WaitlistEntry.id != accepting_entry_id)
    else:
        held_query = held_query.where(WaitlistEntry.user_id != user.id)
    if db.scalar(held_query):
        raise Conflict("This time is being held for someone on the waitlist")

    overlap = db.scalar(
        select(Booking.id).where(
            Booking.resource_id == resource.id,
            Booking.status.in_(SLOT_HOLDING_STATUSES),
            Booking.start_at < buffer_end,
            Booking.buffer_end_at > start,
        )
    )
    if overlap:
        raise Conflict(SLOT_TAKEN)


def _check_user_limit(db: Session, user: User, policy: EffectivePolicy, now: datetime) -> None:
    if is_admin(user):
        return
    active = db.scalar(
        select(func.count())
        .select_from(Booking)
        .where(
            Booking.user_id == user.id,
            Booking.status.in_(ACTIVE_STATUSES),
            Booking.end_at > now,
        )
    )
    if (active or 0) >= policy.max_active_bookings_per_user:
        raise Conflict(
            f"You already have {active} upcoming bookings "
            f"(limit {policy.max_active_bookings_per_user})"
        )


# ---------------------------------------------------------------- create


def create_booking(
    db: Session,
    *,
    user: User,
    resource_id: uuid.UUID,
    start_at: datetime,
    end_at: datetime,
    purpose: str,
    attendees: int | None,
    ip: str | None,
    accepting_entry: WaitlistEntry | None = None,
) -> Booking:
    """Create a booking, or raise. Commits on success."""
    start, end = to_utc(start_at), to_utc(end_at)
    now = utcnow()
    try:
        resource = get_resource_in_tenant(db, user.tenant_id, resource_id, for_update=True)
        manager = can_manage(db, user, resource.id)
        if resource.status == "inactive" and not manager:
            raise NotFound("Resource not found")
        if resource.status != "active":
            raise Conflict(f"{resource.name} cannot be booked right now ({resource.status})")

        policy = policy_for_resource(db, resource)
        validate_booking_times(db, resource, policy, start, end, now)
        if attendees is not None and attendees > resource.capacity:
            raise UnprocessableEntity(f"{resource.name} holds at most {resource.capacity} people")
        _check_user_limit(db, user, policy, now)

        buffer_end = end + timedelta(minutes=policy.buffer_minutes)
        _check_free(
            db,
            resource,
            user,
            start,
            end,
            buffer_end,
            now,
            accepting_entry.id if accepting_entry else None,
        )

        needs_approval = policy.requires_approval and not manager
        booking = Booking(
            id=uuid.uuid4(),
            tenant_id=user.tenant_id,
            resource_id=resource.id,
            user_id=user.id,
            start_at=start,
            end_at=end,
            buffer_end_at=buffer_end,
            purpose=purpose,
            attendees=attendees,
            status="pending" if needs_approval else "confirmed",
            checkin_token=None if needs_approval else new_checkin_token(),
        )
        db.add(booking)
        db.flush()
    except (IntegrityError, DBAPIError) as exc:
        db.rollback()
        code = getattr(getattr(exc, "orig", None), "sqlstate", None)
        if code in (EXCLUSION_VIOLATION, DEADLOCK_DETECTED):
            raise Conflict(SLOT_TAKEN)
        raise

    tz_name = resource_timezone(db, resource)
    when = f"{_fmt(start, tz_name)} – {end.astimezone(zone(tz_name)):%H:%M}"
    if needs_approval:
        notify(
            db,
            tenant_id=user.tenant_id,
            user_id=user.id,
            type="booking_pending",
            title=f"Booking request sent: {resource.name}",
            body=f"Your request for {resource.name} on {when} is waiting for approval.",
            booking_id=booking.id,
        )
        reviewers = managers_of(db, [resource.id])[resource.id] or list(
            db.scalars(
                select(User).where(
                    User.tenant_id == user.tenant_id,
                    User.role_id == RoleId.ADMIN,
                    User.is_active,
                )
            )
        )
        for reviewer in reviewers:
            notify(
                db,
                tenant_id=user.tenant_id,
                user_id=reviewer.id,
                type="approval_needed",
                title=f"Approval needed: {resource.name}",
                body=f"{user.full_name} requested {resource.name} on {when}: {purpose}",
                booking_id=booking.id,
            )
    else:
        notify(
            db,
            tenant_id=user.tenant_id,
            user_id=user.id,
            type="booking_confirmed",
            title=f"Booking confirmed: {resource.name}",
            body=f"{resource.name} is booked for you on {when}.",
            booking_id=booking.id,
        )
    audit.record(
        db,
        tenant_id=user.tenant_id,
        actor_id=user.id,
        action="booking.created",
        entity_type="booking",
        entity_id=booking.id,
        details={
            "resource_id": str(resource.id),
            "start_at": start.isoformat(),
            "end_at": end.isoformat(),
            "status": booking.status,
            "from_waitlist": str(accepting_entry.id) if accepting_entry else None,
        },
        ip=ip,
    )
    if accepting_entry is not None:
        accepting_entry.status = "accepted"
        accepting_entry.booking_id = booking.id
    db.commit()
    return booking


# ---------------------------------------------------------------- read


def _load(db: Session, tenant_id: uuid.UUID, booking_id: uuid.UUID, *, lock: bool = False):
    query = select(Booking).where(Booking.id == booking_id, Booking.tenant_id == tenant_id)
    if lock:
        query = query.with_for_update()
    booking = db.scalars(query).first()
    if booking is None:
        raise NotFound("Booking not found")
    return booking


def get_booking_for(db: Session, user: User, booking_id: uuid.UUID) -> Booking:
    booking = _load(db, user.tenant_id, booking_id)
    if booking.user_id != user.id and not can_manage(db, user, booking.resource_id):
        raise NotFound("Booking not found")
    return booking


def cancel_allowed(
    booking: Booking, user: User, manager: bool, policy: EffectivePolicy, now: datetime
) -> tuple[bool, str]:
    if booking.status not in ACTIVE_STATUSES:
        return False, f"A {booking.status} booking cannot be cancelled"
    if manager:
        if now >= booking.end_at:
            return False, "This booking has already ended"
        return True, ""
    if booking.user_id != user.id:
        return False, "You can only cancel your own bookings"
    if now >= booking.start_at:
        return False, "This booking has already started"
    if booking.status == "confirmed":
        deadline = booking.start_at - timedelta(hours=policy.cancellation_deadline_hours)
        if now > deadline:
            return (
                False,
                f"Bookings can be cancelled up to {policy.cancellation_deadline_hours} hours "
                "before they start",
            )
    return True, ""


def cancel_booking(
    db: Session, *, user: User, booking_id: uuid.UUID, reason: str | None, ip: str
) -> Booking:
    booking = _load(db, user.tenant_id, booking_id, lock=True)
    manager = can_manage(db, user, booking.resource_id)
    if booking.user_id != user.id and not manager:
        raise NotFound("Booking not found")
    resource = db.get(Resource, booking.resource_id)
    policy = policy_for_resource(db, resource)
    allowed, why = cancel_allowed(booking, user, manager, policy, utcnow())
    if not allowed:
        raise Conflict(why)

    booking.status = "cancelled"
    booking.cancelled_at = utcnow()
    booking.cancelled_by = user.id
    booking.cancellation_reason = reason
    booking.checkin_token = None
    if booking.user_id != user.id:
        tz_name = resource_timezone(db, resource)
        notify(
            db,
            tenant_id=booking.tenant_id,
            user_id=booking.user_id,
            type="booking_cancelled",
            title=f"Booking cancelled: {resource.name}",
            body=(
                f"Your booking of {resource.name} on {_fmt(booking.start_at, tz_name)} was "
                f"cancelled by {user.full_name}" + (f": {reason}" if reason else ".")
            ),
            booking_id=booking.id,
        )
    audit.record(
        db,
        tenant_id=booking.tenant_id,
        actor_id=user.id,
        action="booking.cancelled",
        entity_type="booking",
        entity_id=booking.id,
        details={"reason": reason, "by_owner": booking.user_id == user.id},
        ip=ip,
    )
    db.commit()
    _after_slot_freed(db, booking.tenant_id, booking.resource_id)
    return booking


def review_booking(
    db: Session,
    *,
    user: User,
    booking_id: uuid.UUID,
    approve: bool,
    note: str | None,
    ip: str,
) -> Booking:
    booking = _load(db, user.tenant_id, booking_id, lock=True)
    if not can_manage(db, user, booking.resource_id):
        raise NotFound("Booking not found")
    if booking.status != "pending":
        raise Conflict(f"Only pending bookings can be reviewed (this one is {booking.status})")
    if approve and booking.start_at <= utcnow():
        raise Conflict("This booking has already started; it can only be rejected")

    resource = db.get(Resource, booking.resource_id)
    tz_name = resource_timezone(db, resource)
    booking.decided_by = user.id
    booking.decided_at = utcnow()
    booking.decision_note = note
    if approve:
        booking.status = "confirmed"
        booking.checkin_token = new_checkin_token()
        title, kind = f"Booking approved: {resource.name}", "booking_approved"
        body = f"Your booking of {resource.name} on {_fmt(booking.start_at, tz_name)} is confirmed."
    else:
        booking.status = "rejected"
        title, kind = f"Booking rejected: {resource.name}", "booking_rejected"
        body = (
            f"Your request for {resource.name} on {_fmt(booking.start_at, tz_name)} was rejected."
        )
    if note:
        body += f" Note: {note}"
    notify(
        db,
        tenant_id=booking.tenant_id,
        user_id=booking.user_id,
        type=kind,
        title=title,
        body=body,
        booking_id=booking.id,
    )
    audit.record(
        db,
        tenant_id=booking.tenant_id,
        actor_id=user.id,
        action="booking.approved" if approve else "booking.rejected",
        entity_type="booking",
        entity_id=booking.id,
        details={"note": note},
        ip=ip,
    )
    db.commit()
    if not approve:
        _after_slot_freed(db, booking.tenant_id, booking.resource_id)
    return booking


def _after_slot_freed(db: Session, tenant_id: uuid.UUID, resource_id: uuid.UUID) -> None:
    """A slot became free: offer it to the next person on the waitlist."""
    from app.services import waitlist

    waitlist.process_resource(db, tenant_id, resource_id)


def list_my_bookings(
    db: Session, user: User, *, scope: str, status: str | None, limit: int, offset: int
) -> tuple[list[Booking], int]:
    now = utcnow()
    query = select(Booking).where(Booking.user_id == user.id)
    if scope == "upcoming":
        query = query.where(Booking.end_at > now, Booking.status.in_(ACTIVE_STATUSES))
        order = (Booking.start_at.asc(), Booking.id)
    elif scope == "past":
        query = query.where(or_(Booking.end_at <= now, Booking.status.notin_(ACTIVE_STATUSES)))
        order = (Booking.start_at.desc(), Booking.id)
    else:
        order = (Booking.start_at.desc(), Booking.id)
    if status:
        query = query.where(Booking.status == status)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(
        query.options(selectinload(Booking.resource), selectinload(Booking.user))
        .order_by(*order)
        .limit(limit)
        .offset(offset)
    )
    return list(rows), total


def _staff_query(db: Session, user: User):
    query = select(Booking).where(Booking.tenant_id == user.tenant_id)
    if not is_admin(user):
        managed = managed_resource_ids(db, user)
        query = query.where(Booking.resource_id.in_(managed or {uuid.UUID(int=0)}))
    return query


def list_bookings(
    db: Session,
    user: User,
    *,
    status: str | None,
    resource_id: uuid.UUID | None,
    start: datetime | None,
    end: datetime | None,
    limit: int,
    offset: int,
) -> tuple[list[Booking], int]:
    """Bookings a manager (own resources) or admin (whole tenant) can review."""
    query = _staff_query(db, user)
    if status:
        query = query.where(Booking.status == status)
    if resource_id:
        query = query.where(Booking.resource_id == resource_id)
    if start:
        query = query.where(Booking.end_at > to_utc(start))
    if end:
        query = query.where(Booking.start_at < to_utc(end))
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(
        query.options(selectinload(Booking.resource), selectinload(Booking.user))
        .order_by(Booking.start_at.asc(), Booking.id)
        .limit(limit)
        .offset(offset)
    )
    return list(rows), total


def booking_views(db: Session, user: User, bookings: list[Booking]) -> list[dict[str, Any]]:
    """Booking rows plus per-viewer flags (can_cancel, can_review) and check-in time."""
    if not bookings:
        return []
    ids = [b.id for b in bookings]
    checkins = dict(
        db.execute(
            select(CheckIn.booking_id, CheckIn.checked_in_at).where(CheckIn.booking_id.in_(ids))
        ).all()
    )
    managed = managed_resource_ids(db, user)
    admin = is_admin(user)
    now = utcnow()
    policies: dict[uuid.UUID, EffectivePolicy] = {}
    views = []
    for booking in bookings:
        manager = admin or booking.resource_id in managed
        if booking.resource_id not in policies:
            policies[booking.resource_id] = policy_for_resource(db, booking.resource)
        can_cancel, _ = cancel_allowed(booking, user, manager, policies[booking.resource_id], now)
        views.append(
            {
                "booking": booking,
                "checked_in_at": checkins.get(booking.id),
                "can_cancel": can_cancel,
                "can_review": manager and booking.status == "pending",
                "has_qr": booking.user_id == user.id
                and booking.status == "confirmed"
                and booking.checkin_token is not None
                and booking.end_at > now,
            }
        )
    return views


# ---------------------------------------------------------------- export


def _safe_cell(value: Any) -> str:
    """Stop spreadsheet formula injection: cells starting with = + - @ are prefixed with '."""
    text = "" if value is None else str(value)
    if text and text[0] in "=+-@\t\r":
        return "'" + text
    return text


def export_csv(
    db: Session, user: User, *, start: datetime | None, end: datetime | None
) -> Iterator[str]:
    query = _staff_query(db, user)
    if start:
        query = query.where(Booking.end_at > to_utc(start))
    if end:
        query = query.where(Booking.start_at < to_utc(end))
    rows = db.scalars(
        query.options(selectinload(Booking.resource), selectinload(Booking.user)).order_by(
            Booking.start_at
        )
    )
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(
        [
            "booking_id",
            "resource",
            "user_name",
            "user_email",
            "start_utc",
            "end_utc",
            "status",
            "purpose",
            "attendees",
            "created_utc",
        ]
    )
    yield buffer.getvalue()
    for booking in rows:
        buffer.seek(0)
        buffer.truncate()
        writer.writerow(
            [
                booking.id,
                _safe_cell(booking.resource.name),
                _safe_cell(booking.user.full_name),
                _safe_cell(booking.user.email),
                booking.start_at.isoformat(),
                booking.end_at.isoformat(),
                booking.status,
                _safe_cell(booking.purpose),
                booking.attendees or "",
                booking.created_at.isoformat(),
            ]
        )
        yield buffer.getvalue()
