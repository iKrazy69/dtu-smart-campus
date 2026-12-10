"""Resources and everything that describes when they can be used."""

import uuid
from datetime import datetime, time

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    Time,
    UniqueConstraint,
    Uuid,
    false,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, created_at_col, updated_at_col, uuid_pk
from app.models._helpers import in_check

RESOURCE_STATUSES = ("active", "maintenance", "inactive")
BLOCK_KINDS = ("maintenance", "blocked")


class ResourceCategory(Base):
    """E.g. Classroom, Seminar hall, Lab, Sports facility, Equipment."""

    __tablename__ = "resource_categories"
    __table_args__ = (
        UniqueConstraint("tenant_id", "name"),
        UniqueConstraint("tenant_id", "id"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("tenants.id"))
    name: Mapped[str] = mapped_column(String(100))
    description: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at_col()


class Resource(Base):
    """Something that can be booked for a time range."""

    __tablename__ = "resources"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "category_id"],
            ["resource_categories.tenant_id", "resource_categories.id"],
        ),
        UniqueConstraint("tenant_id", "name"),
        UniqueConstraint("tenant_id", "id"),
        CheckConstraint("capacity > 0", name="capacity_positive"),
        CheckConstraint(in_check("status", RESOURCE_STATUSES), name="status_valid"),
        CheckConstraint("closing_time > opening_time", name="closing_after_opening"),
        CheckConstraint(
            "max_duration_minutes IS NULL OR max_duration_minutes > 0", name="max_duration_positive"
        ),
        CheckConstraint(
            "buffer_minutes IS NULL OR buffer_minutes >= 0", name="buffer_non_negative"
        ),
        CheckConstraint(
            "advance_booking_days IS NULL OR advance_booking_days > 0", name="advance_days_positive"
        ),
        CheckConstraint(
            "cancellation_deadline_hours IS NULL OR cancellation_deadline_hours >= 0",
            name="cancel_deadline_non_negative",
        ),
        Index("ix_resources_tenant_category", "tenant_id", "category_id"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("tenants.id"))
    category_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    name: Mapped[str] = mapped_column(String(150))
    description: Mapped[str | None] = mapped_column(Text)
    building: Mapped[str | None] = mapped_column(String(150))
    location: Mapped[str | None] = mapped_column(String(255))
    capacity: Mapped[int] = mapped_column(Integer)
    facilities: Mapped[list[str]] = mapped_column(
        ARRAY(String(100)), default=list, server_default=text("'{}'")
    )
    status: Mapped[str] = mapped_column(String(20), default="active", server_default="active")
    requires_approval: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    max_duration_minutes: Mapped[int | None] = mapped_column(Integer)
    buffer_minutes: Mapped[int | None] = mapped_column(Integer)
    advance_booking_days: Mapped[int | None] = mapped_column(Integer)
    cancellation_deadline_hours: Mapped[int | None] = mapped_column(Integer)
    opening_time: Mapped[time] = mapped_column(
        Time, default=time(8, 0), server_default=text("'08:00'")
    )
    closing_time: Mapped[time] = mapped_column(
        Time, default=time(20, 0), server_default=text("'20:00'")
    )
    created_at: Mapped[datetime] = created_at_col()
    updated_at: Mapped[datetime] = updated_at_col()

    category: Mapped[ResourceCategory] = relationship(
        primaryjoin="Resource.category_id == ResourceCategory.id",
        foreign_keys="Resource.category_id",
        viewonly=True,
        lazy="joined",
    )


class ResourceManager(Base):
    """Links a manager to a resource they look after."""

    __tablename__ = "resource_managers"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "resource_id"],
            ["resources.tenant_id", "resources.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "user_id"], ["users.tenant_id", "users.id"], ondelete="CASCADE"
        ),
        Index("ix_resource_managers_user_id", "user_id"),
    )

    resource_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("tenants.id"))
    assigned_at: Mapped[datetime] = created_at_col()
    assigned_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL")
    )


class AvailabilitySchedule(Base):
    """Opening hours for one weekday, overriding the resource's default hours.

    weekday: 0 = Monday ... 6 = Sunday (same as Python's date.weekday()).
    Times are in the tenant's local time zone.
    """

    __tablename__ = "availability_schedules"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "resource_id"],
            ["resources.tenant_id", "resources.id"],
            ondelete="CASCADE",
        ),
        CheckConstraint("weekday BETWEEN 0 AND 6", name="weekday_range"),
        CheckConstraint(
            "is_closed OR (open_time IS NOT NULL AND close_time IS NOT NULL "
            "AND close_time > open_time)",
            name="hours_valid",
        ),
    )

    resource_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    weekday: Mapped[int] = mapped_column(SmallInteger, primary_key=True, autoincrement=False)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("tenants.id"))
    open_time: Mapped[time | None] = mapped_column(Time)
    close_time: Mapped[time | None] = mapped_column(Time)
    is_closed: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())


class BlockedSlot(Base):
    """A period when a resource cannot be booked (maintenance or a manual block)."""

    __tablename__ = "blocked_slots"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "resource_id"],
            ["resources.tenant_id", "resources.id"],
            ondelete="CASCADE",
        ),
        UniqueConstraint("resource_id", "start_at", "end_at"),
        CheckConstraint("end_at > start_at", name="end_after_start"),
        CheckConstraint(in_check("kind", BLOCK_KINDS), name="kind_valid"),
        Index("ix_blocked_slots_resource_start", "resource_id", "start_at"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("tenants.id"))
    resource_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    start_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    end_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    kind: Mapped[str] = mapped_column(String(20), default="blocked", server_default="blocked")
    reason: Mapped[str | None] = mapped_column(String(500))
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = created_at_col()
