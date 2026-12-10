"""Waitlist: queue for a taken time slot, get an offer when it frees up.

Rules:
- You can only join for a time that is currently taken (if it is free, just book it).
- Order is first come, first served (created_at, id). Position is computed, not stored.
- When a slot frees up, `process_resource` offers it to the first waiting person whose
  whole requested range is now free. The offer expires after `waitlist_offer_minutes`.
- An exclusion constraint on offered entries makes it impossible to offer
  overlapping times to two people, even if two processes run at once.
- Accepting an offer creates the booking through the normal booking engine, with
  all its checks, in the same transaction that marks the entry accepted.
"""

import logging
import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.core.errors import Conflict, NotFound, UnprocessableEntity
from app.models import BlockedSlot, Booking, Resource, User, WaitlistEntry
from app.models.booking import SLOT_HOLDING_STATUSES, WAITLIST_OPEN_STATUSES
from app.services import audit
from app.services.availability import resource_timezone
from app.services.notifications import notify
from app.services.policies import policy_for_resource
from app.services.scope import can_manage, get_resource_in_tenant, is_admin, managed_resource_ids
from app.utils.time import to_utc, utcnow, zone

logger = logging.getLogger(__name__)


def _fmt(entry: WaitlistEntry, tz_name: str) -> str:
    tz = zone(tz_name)
    return f"{entry.start_at.astimezone(tz):%d %b %Y, %H:%M}–{entry.end_at.astimezone(tz):%H:%M}"


def _is_free(
    db: Session,
    resource: Resource,
    start: datetime,
    end: datetime,
    buffer_minutes: int,
    now: datetime,
    ignore_entry: uuid.UUID | None = None,
) -> bool:
    if db.scalar(
        select(BlockedSlot.id).where(
            BlockedSlot.resource_id == resource.id,
            BlockedSlot.start_at < end,
            BlockedSlot.end_at > start,
        )
    ):
        return False
    buffer_end = end + timedelta(minutes=buffer_minutes)
    if db.scalar(
        select(Booking.id).where(
            Booking.resource_id == resource.id,
            Booking.status.in_(SLOT_HOLDING_STATUSES),
            Booking.start_at < buffer_end,
            Booking.buffer_end_at > start,
        )
    ):
        return False
    offers = select(WaitlistEntry.id).where(
        WaitlistEntry.resource_id == resource.id,
        WaitlistEntry.status == "offered",
        WaitlistEntry.offer_expires_at > now,
        WaitlistEntry.start_at < end,
        WaitlistEntry.end_at > start,
    )
    if ignore_entry is not None:
        offers = offers.where(WaitlistEntry.id != ignore_entry)
    return db.scalar(offers) is None


def join(
    db: Session,
    *,
    user: User,
    resource_id: uuid.UUID,
    start_at: datetime,
    end_at: datetime,
    purpose: str,
    attendees: int | None,
    ip: str,
) -> WaitlistEntry:
    from app.services.bookings import validate_booking_times

    start, end, now = to_utc(start_at), to_utc(end_at), utcnow()
    resource = get_resource_in_tenant(db, user.tenant_id, resource_id, for_update=True)
    if resource.status == "inactive" and not can_manage(db, user, resource.id):
        raise NotFound("Resource not found")
    if resource.status != "active":
        raise Conflict(f"{resource.name} cannot be booked right now ({resource.status})")
    policy = policy_for_resource(db, resource)
    validate_booking_times(db, resource, policy, start, end, now)
    if attendees is not None and attendees > resource.capacity:
        raise UnprocessableEntity(f"{resource.name} holds at most {resource.capacity} people")
    if db.scalar(
        select(BlockedSlot.id).where(
            BlockedSlot.resource_id == resource.id,
            BlockedSlot.start_at < end,
            BlockedSlot.end_at > start,
        )
    ):
        raise Conflict("The resource is blocked during that time")
    if _is_free(db, resource, start, end, policy.buffer_minutes, now):
        raise Conflict("This time is free. Book it directly instead of joining the waitlist.")

    open_entries = db.scalar(
        select(func.count())
        .select_from(WaitlistEntry)
        .where(
            WaitlistEntry.user_id == user.id,
            WaitlistEntry.status.in_(WAITLIST_OPEN_STATUSES),
        )
    )
    if (open_entries or 0) >= policy.max_active_bookings_per_user:
        raise Conflict(
            f"You are already waiting for {open_entries} slots "
            f"(limit {policy.max_active_bookings_per_user})"
        )

    entry = WaitlistEntry(
        id=uuid.uuid4(),
        tenant_id=user.tenant_id,
        resource_id=resource.id,
        user_id=user.id,
        start_at=start,
        end_at=end,
        purpose=purpose,
        attendees=attendees,
        status="waiting",
    )
    db.add(entry)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise Conflict("You are already on the waitlist for this time")
    notify(
        db,
        tenant_id=user.tenant_id,
        user_id=user.id,
        type="waitlist_joined",
        title=f"On the waitlist: {resource.name}",
        body=(
            f"You are on the waitlist for {resource.name} on "
            f"{_fmt(entry, resource_timezone(db, resource))}. We will tell you if it frees up."
        ),
    )
    audit.record(
        db,
        tenant_id=user.tenant_id,
        actor_id=user.id,
        action="waitlist.joined",
        entity_type="waitlist_entry",
        entity_id=entry.id,
        details={"resource_id": str(resource.id), "start_at": start.isoformat()},
        ip=ip,
    )
    db.commit()
    return entry


def process_resource(db: Session, tenant_id: uuid.UUID, resource_id: uuid.UUID) -> int:
    """Expire stale offers, then offer freed time to waiting users in order. Returns offers made."""
    resource = get_resource_in_tenant(db, tenant_id, resource_id, for_update=True)
    policy = policy_for_resource(db, resource)
    tz_name = resource_timezone(db, resource)
    now = utcnow()

    stale = db.scalars(
        select(WaitlistEntry).where(
            WaitlistEntry.resource_id == resource.id,
            WaitlistEntry.status.in_(WAITLIST_OPEN_STATUSES),
            (
                (WaitlistEntry.status == "offered") & (WaitlistEntry.offer_expires_at <= now)
                | (WaitlistEntry.start_at <= now)
            ),
        )
    ).all()
    for entry in stale:
        was_offered = entry.status == "offered"
        entry.status = "expired"
        if was_offered:
            notify(
                db,
                tenant_id=tenant_id,
                user_id=entry.user_id,
                type="waitlist_expired",
                title=f"Waitlist offer expired: {resource.name}",
                body=f"Your offer for {resource.name} on {_fmt(entry, tz_name)} has expired.",
            )
    db.flush()

    offered = 0
    if resource.status == "active":
        waiting = db.scalars(
            select(WaitlistEntry)
            .where(WaitlistEntry.resource_id == resource.id, WaitlistEntry.status == "waiting")
            .order_by(WaitlistEntry.created_at, WaitlistEntry.id)
        ).all()
        for entry in waiting:
            if not _is_free(db, resource, entry.start_at, entry.end_at, policy.buffer_minutes, now):
                continue
            entry.status = "offered"
            entry.offered_at = now
            entry.offer_expires_at = min(
                now + timedelta(minutes=policy.waitlist_offer_minutes), entry.start_at
            )
            db.flush()
            offered += 1
            notify(
                db,
                tenant_id=tenant_id,
                user_id=entry.user_id,
                type="waitlist_offer",
                title=f"A slot is free: {resource.name}",
                body=(
                    f"{resource.name} on {_fmt(entry, tz_name)} is now available for you. "
                    f"Accept before {entry.offer_expires_at.astimezone(zone(tz_name)):%H:%M} "
                    "or it goes to the next person."
                ),
            )
            audit.record(
                db,
                tenant_id=tenant_id,
                actor_id=None,
                action="waitlist.offered",
                entity_type="waitlist_entry",
                entity_id=entry.id,
                details={"expires_at": entry.offer_expires_at.isoformat()},
            )
    db.commit()
    return offered


def _own_entry(db: Session, user: User, entry_id: uuid.UUID) -> WaitlistEntry:
    entry = db.get(WaitlistEntry, entry_id)
    if entry is None or entry.user_id != user.id:
        raise NotFound("Waitlist entry not found")
    return entry


def accept(db: Session, *, user: User, entry_id: uuid.UUID, ip: str) -> Booking:
    from app.services.bookings import create_booking

    entry = _own_entry(db, user, entry_id)
    # Same lock order as everywhere else: resource row first, then the entry.
    get_resource_in_tenant(db, user.tenant_id, entry.resource_id, for_update=True)
    entry = db.scalars(
        select(WaitlistEntry)
        .where(WaitlistEntry.id == entry_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).one()
    if entry.status != "offered":
        raise Conflict("This offer is no longer available")
    if entry.offer_expires_at is None or entry.offer_expires_at <= utcnow():
        db.rollback()
        process_resource(db, entry.tenant_id, entry.resource_id)
        raise Conflict("This offer has expired")
    return create_booking(
        db,
        user=user,
        resource_id=entry.resource_id,
        start_at=entry.start_at,
        end_at=entry.end_at,
        purpose=entry.purpose,
        attendees=entry.attendees,
        ip=ip,
        accepting_entry=entry,
    )


def leave(db: Session, *, user: User, entry_id: uuid.UUID, ip: str) -> WaitlistEntry:
    """Decline an offer or leave the queue."""
    entry = _own_entry(db, user, entry_id)
    if entry.status not in WAITLIST_OPEN_STATUSES:
        raise Conflict(f"This entry is already {entry.status}")
    was_offered = entry.status == "offered"
    entry.status = "declined" if was_offered else "cancelled"
    audit.record(
        db,
        tenant_id=user.tenant_id,
        actor_id=user.id,
        action="waitlist.declined" if was_offered else "waitlist.left",
        entity_type="waitlist_entry",
        entity_id=entry.id,
        ip=ip,
    )
    db.commit()
    if was_offered:
        process_resource(db, entry.tenant_id, entry.resource_id)
    return entry


def positions(db: Session, entries: list[WaitlistEntry]) -> dict[uuid.UUID, int]:
    """Queue position of each waiting entry among overlapping waiting entries."""
    result: dict[uuid.UUID, int] = {}
    for entry in entries:
        if entry.status != "waiting":
            continue
        ahead = db.scalar(
            select(func.count())
            .select_from(WaitlistEntry)
            .where(
                WaitlistEntry.resource_id == entry.resource_id,
                WaitlistEntry.status == "waiting",
                WaitlistEntry.start_at < entry.end_at,
                WaitlistEntry.end_at > entry.start_at,
                (WaitlistEntry.created_at < entry.created_at)
                | ((WaitlistEntry.created_at == entry.created_at) & (WaitlistEntry.id < entry.id)),
            )
        )
        result[entry.id] = (ahead or 0) + 1
    return result


def list_mine(db: Session, user: User, *, include_closed: bool) -> list[WaitlistEntry]:
    query = select(WaitlistEntry).where(WaitlistEntry.user_id == user.id)
    if not include_closed:
        query = query.where(WaitlistEntry.status.in_(WAITLIST_OPEN_STATUSES))
    return list(db.scalars(query.order_by(WaitlistEntry.start_at)))


def list_staff(
    db: Session, user: User, *, resource_id: uuid.UUID | None, status: str | None
) -> list[WaitlistEntry]:
    query = select(WaitlistEntry).where(WaitlistEntry.tenant_id == user.tenant_id)
    if not is_admin(user):
        managed = managed_resource_ids(db, user)
        query = query.where(WaitlistEntry.resource_id.in_(managed or {uuid.UUID(int=0)}))
    if resource_id:
        query = query.where(WaitlistEntry.resource_id == resource_id)
    query = query.where(
        WaitlistEntry.status == status
        if status
        else WaitlistEntry.status.in_(WAITLIST_OPEN_STATUSES)
    )
    return list(db.scalars(query.order_by(WaitlistEntry.start_at, WaitlistEntry.created_at)))


def entry_views(db: Session, entries: list[WaitlistEntry]) -> list[dict[str, Any]]:
    resources = {
        r.id: r
        for r in db.scalars(
            select(Resource)
            .where(Resource.id.in_({e.resource_id for e in entries} or {uuid.UUID(int=0)}))
            .options(selectinload(Resource.category))
        )
    }
    users = {
        u.id: u
        for u in db.scalars(
            select(User).where(User.id.in_({e.user_id for e in entries} or {uuid.UUID(int=0)}))
        )
    }
    places = positions(db, entries)
    return [
        {
            "entry": e,
            "resource": resources[e.resource_id],
            "user": users[e.user_id],
            "position": places.get(e.id),
        }
        for e in entries
    ]


def resources_needing_processing(db: Session) -> list[tuple[uuid.UUID, uuid.UUID]]:
    """(tenant_id, resource_id) pairs with expired offers or entries whose time has passed."""
    now = utcnow()
    rows = db.execute(
        select(WaitlistEntry.tenant_id, WaitlistEntry.resource_id)
        .where(
            WaitlistEntry.status.in_(WAITLIST_OPEN_STATUSES),
            ((WaitlistEntry.status == "offered") & (WaitlistEntry.offer_expires_at <= now))
            | (WaitlistEntry.start_at <= now),
        )
        .distinct()
    ).all()
    return [(t, r) for t, r in rows]
