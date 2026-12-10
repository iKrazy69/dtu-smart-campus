"""Bookings, waitlist entries and check-ins.

The most important line in this project is the exclusion constraint on
`bookings`: PostgreSQL itself refuses a second active booking whose time range
overlaps an existing one for the same resource, even if two requests arrive at
the same moment.
"""

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    Computed,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.dialects.postgresql import TSTZRANGE, ExcludeConstraint, Range
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, created_at_col, updated_at_col, uuid_pk
from app.models._helpers import in_check
from app.models.resource import Resource
from app.models.user import User

BOOKING_STATUSES = ("pending", "confirmed", "rejected", "cancelled", "completed", "no_show")
# Bookings in these states hold their time slot. Rejected and cancelled ones free it.
SLOT_HOLDING_STATUSES = ("pending", "confirmed", "completed", "no_show")

WAITLIST_STATUSES = ("waiting", "offered", "accepted", "declined", "expired", "cancelled")
WAITLIST_OPEN_STATUSES = ("waiting", "offered")

CHECKIN_METHODS = ("qr", "manual")


class Booking(Base):
    __tablename__ = "bookings"
    __table_args__ = (
        ForeignKeyConstraint(["tenant_id", "resource_id"], ["resources.tenant_id", "resources.id"]),
        ForeignKeyConstraint(["tenant_id", "user_id"], ["users.tenant_id", "users.id"]),
        UniqueConstraint("tenant_id", "id"),
        CheckConstraint("end_at > start_at", name="end_after_start"),
        CheckConstraint("buffer_end_at >= end_at", name="buffer_end_after_end"),
        CheckConstraint(in_check("status", BOOKING_STATUSES), name="status_valid"),
        CheckConstraint("attendees IS NULL OR attendees > 0", name="attendees_positive"),
        ExcludeConstraint(
            ("resource_id", "="),
            ("period", "&&"),
            name="ex_bookings_no_overlap",
            using="gist",
            where=text(in_check("status", SLOT_HOLDING_STATUSES)),
        ),
        Index("ix_bookings_user_start", "user_id", "start_at"),
        Index("ix_bookings_resource_start", "resource_id", "start_at"),
        Index("ix_bookings_tenant_status_start", "tenant_id", "status", "start_at"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("tenants.id"))
    resource_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    start_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    end_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # end_at + the buffer time that applied when the booking was made.
    buffer_end_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Filled in by PostgreSQL: the half-open range [start_at, buffer_end_at).
    period: Mapped[Range[datetime]] = mapped_column(
        TSTZRANGE, Computed("tstzrange(start_at, buffer_end_at, '[)')", persisted=True)
    )
    purpose: Mapped[str] = mapped_column(String(500))
    attendees: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20))
    decided_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL")
    )
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision_note: Mapped[str | None] = mapped_column(String(500))
    cancelled_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL")
    )
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancellation_reason: Mapped[str | None] = mapped_column(String(500))
    checkin_token: Mapped[str | None] = mapped_column(String(64), unique=True)
    reminder_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created_at_col()
    updated_at: Mapped[datetime] = updated_at_col()

    resource: Mapped[Resource] = relationship(
        primaryjoin="Booking.resource_id == Resource.id",
        foreign_keys="Booking.resource_id",
        viewonly=True,
    )
    user: Mapped[User] = relationship(
        primaryjoin="Booking.user_id == User.id",
        foreign_keys="Booking.user_id",
        viewonly=True,
    )


class WaitlistEntry(Base):
    """A request to be offered a time range if it becomes free.

    Position in the queue is not stored; it is the order of `created_at, id`.
    """

    __tablename__ = "waitlist_entries"
    __table_args__ = (
        ForeignKeyConstraint(["tenant_id", "resource_id"], ["resources.tenant_id", "resources.id"]),
        ForeignKeyConstraint(["tenant_id", "user_id"], ["users.tenant_id", "users.id"]),
        CheckConstraint("end_at > start_at", name="end_after_start"),
        CheckConstraint(in_check("status", WAITLIST_STATUSES), name="status_valid"),
        CheckConstraint(
            "status <> 'offered' OR (offered_at IS NOT NULL AND offer_expires_at IS NOT NULL)",
            name="offer_has_expiry",
        ),
        CheckConstraint("attendees IS NULL OR attendees > 0", name="attendees_positive"),
        # A user cannot queue twice for the exact same slot while the first request is open.
        Index(
            "uq_waitlist_entries_open_request",
            "user_id",
            "resource_id",
            "start_at",
            "end_at",
            unique=True,
            postgresql_where=text(in_check("status", WAITLIST_OPEN_STATUSES)),
        ),
        # Two waitlist users can never hold an offer for overlapping times on one resource.
        ExcludeConstraint(
            ("resource_id", "="),
            ("period", "&&"),
            name="ex_waitlist_entries_one_offer",
            using="gist",
            where=text("status = 'offered'"),
        ),
        Index("ix_waitlist_entries_resource_status_created", "resource_id", "status", "created_at"),
        Index("ix_waitlist_entries_user_id", "user_id"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("tenants.id"))
    resource_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    start_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    end_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    period: Mapped[Range[datetime]] = mapped_column(
        TSTZRANGE, Computed("tstzrange(start_at, end_at, '[)')", persisted=True)
    )
    purpose: Mapped[str] = mapped_column(String(500))
    attendees: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20), default="waiting", server_default="waiting")
    offered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    offer_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    booking_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("bookings.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = created_at_col()
    updated_at: Mapped[datetime] = updated_at_col()


class CheckIn(Base):
    """Proof that someone turned up for a booking. One per booking, enforced by UNIQUE."""

    __tablename__ = "checkins"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "booking_id"], ["bookings.tenant_id", "bookings.id"], ondelete="CASCADE"
        ),
        UniqueConstraint("booking_id"),
        CheckConstraint(in_check("method", CHECKIN_METHODS), name="method_valid"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("tenants.id"))
    booking_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    checked_in_at: Mapped[datetime] = created_at_col()
    verified_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL")
    )
    method: Mapped[str] = mapped_column(String(10))
