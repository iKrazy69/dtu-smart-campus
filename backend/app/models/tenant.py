"""Tenants (universities) and their booking policy."""

import uuid
from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, ForeignKey, Integer, String, Uuid, true
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, created_at_col, updated_at_col, uuid_pk


class Tenant(Base):
    """One university. Every tenant-owned row in the database points to one of these."""

    __tablename__ = "tenants"
    __table_args__ = (CheckConstraint("slug ~ '^[a-z0-9]+(-[a-z0-9]+)*$'", name="slug_format"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    name: Mapped[str] = mapped_column(String(200))
    slug: Mapped[str] = mapped_column(String(50), unique=True)
    timezone: Mapped[str] = mapped_column(
        String(64), default="Asia/Kolkata", server_default="Asia/Kolkata"
    )
    allowed_email_domain: Mapped[str | None] = mapped_column(String(255))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())
    created_at: Mapped[datetime] = created_at_col()


def _policy_int(default: int) -> Mapped[int]:
    return mapped_column(Integer, default=default, server_default=str(default))


class BookingPolicy(Base):
    """Booking rules for one tenant. A resource may override some of them."""

    __tablename__ = "booking_policies"
    __table_args__ = (
        CheckConstraint("min_duration_minutes > 0", name="min_duration_positive"),
        CheckConstraint("max_duration_minutes >= min_duration_minutes", name="max_ge_min"),
        CheckConstraint("advance_booking_days > 0", name="advance_days_positive"),
        CheckConstraint("cancellation_deadline_hours >= 0", name="cancel_deadline_non_negative"),
        CheckConstraint("buffer_minutes >= 0", name="buffer_non_negative"),
        CheckConstraint("slot_minutes IN (5, 10, 15, 20, 30, 60)", name="slot_minutes_allowed"),
        CheckConstraint("max_active_bookings_per_user > 0", name="max_active_positive"),
        CheckConstraint("waitlist_offer_minutes > 0", name="offer_minutes_positive"),
        CheckConstraint("checkin_grace_minutes >= 0", name="grace_non_negative"),
        CheckConstraint("checkin_opens_minutes_before >= 0", name="checkin_opens_non_negative"),
        CheckConstraint("reminder_minutes_before >= 0", name="reminder_non_negative"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), primary_key=True
    )
    max_duration_minutes: Mapped[int] = _policy_int(240)
    min_duration_minutes: Mapped[int] = _policy_int(30)
    advance_booking_days: Mapped[int] = _policy_int(30)
    cancellation_deadline_hours: Mapped[int] = _policy_int(2)
    buffer_minutes: Mapped[int] = _policy_int(0)
    slot_minutes: Mapped[int] = _policy_int(30)
    max_active_bookings_per_user: Mapped[int] = _policy_int(5)
    waitlist_offer_minutes: Mapped[int] = _policy_int(30)
    checkin_grace_minutes: Mapped[int] = _policy_int(15)
    checkin_opens_minutes_before: Mapped[int] = _policy_int(15)
    reminder_minutes_before: Mapped[int] = _policy_int(60)
    updated_at: Mapped[datetime] = updated_at_col()
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL")
    )
