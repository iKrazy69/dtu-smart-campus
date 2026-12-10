"""Booking policy: tenant defaults, per-resource overrides, and the merge of the two."""

import uuid
from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.core.errors import BadRequest
from app.models import BookingPolicy, Resource, User
from app.services import audit


@dataclass(frozen=True)
class EffectivePolicy:
    """The rules that actually apply to one resource."""

    max_duration_minutes: int
    min_duration_minutes: int
    advance_booking_days: int
    cancellation_deadline_hours: int
    buffer_minutes: int
    slot_minutes: int
    max_active_bookings_per_user: int
    waitlist_offer_minutes: int
    checkin_grace_minutes: int
    checkin_opens_minutes_before: int
    reminder_minutes_before: int
    requires_approval: bool


def _pick(override: int | None, default: int) -> int:
    return default if override is None else override


def effective_policy(policy: BookingPolicy, resource: Resource) -> EffectivePolicy:
    """Resource override if set, otherwise the tenant policy. Pure function: no database."""
    max_duration = _pick(resource.max_duration_minutes, policy.max_duration_minutes)
    return EffectivePolicy(
        max_duration_minutes=max_duration,
        # A resource may allow less than the tenant minimum; never let min exceed max.
        min_duration_minutes=min(policy.min_duration_minutes, max_duration),
        advance_booking_days=_pick(resource.advance_booking_days, policy.advance_booking_days),
        cancellation_deadline_hours=_pick(
            resource.cancellation_deadline_hours, policy.cancellation_deadline_hours
        ),
        buffer_minutes=_pick(resource.buffer_minutes, policy.buffer_minutes),
        slot_minutes=policy.slot_minutes,
        max_active_bookings_per_user=policy.max_active_bookings_per_user,
        waitlist_offer_minutes=policy.waitlist_offer_minutes,
        checkin_grace_minutes=policy.checkin_grace_minutes,
        checkin_opens_minutes_before=policy.checkin_opens_minutes_before,
        reminder_minutes_before=policy.reminder_minutes_before,
        requires_approval=resource.requires_approval,
    )


def get_policy(db: Session, tenant_id: uuid.UUID) -> BookingPolicy:
    policy = db.get(BookingPolicy, tenant_id)
    if policy is None:
        # Every tenant gets a policy row when it is created; this is a fallback.
        policy = BookingPolicy(tenant_id=tenant_id)
        db.add(policy)
        db.flush()
    return policy


def policy_for_resource(db: Session, resource: Resource) -> EffectivePolicy:
    return effective_policy(get_policy(db, resource.tenant_id), resource)


def update_policy(db: Session, *, admin: User, changes: dict[str, int], ip: str) -> BookingPolicy:
    policy = get_policy(db, admin.tenant_id)
    before = {key: getattr(policy, key) for key in changes}
    for key, value in changes.items():
        setattr(policy, key, value)
    if policy.min_duration_minutes > policy.max_duration_minutes:
        raise BadRequest("min_duration_minutes cannot be larger than max_duration_minutes")
    policy.updated_by = admin.id
    audit.record(
        db,
        tenant_id=admin.tenant_id,
        actor_id=admin.id,
        action="policy.updated",
        entity_type="booking_policy",
        entity_id=admin.tenant_id,
        details={"before": before, "after": changes},
        ip=ip,
    )
    db.commit()
    db.refresh(policy)
    return policy
