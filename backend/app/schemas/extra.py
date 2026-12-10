"""Schemas for waitlist, check-in, notifications, analytics and the audit log."""

import uuid
from datetime import date, datetime
from typing import Any, Literal

from pydantic import AwareDatetime, Field, model_validator

from app.schemas.booking import ResourceBrief, UserBrief
from app.schemas.common import InputModel, OutputModel

# ---------------------------------------------------------------- waitlist


class WaitlistJoin(InputModel):
    resource_id: uuid.UUID
    start_at: AwareDatetime
    end_at: AwareDatetime
    purpose: str = Field(min_length=3, max_length=500)
    attendees: int | None = Field(default=None, ge=1, le=10000)

    @model_validator(mode="after")
    def range_valid(self) -> "WaitlistJoin":
        if self.end_at <= self.start_at:
            raise ValueError("end_at must be after start_at")
        return self


class WaitlistOut(OutputModel):
    id: uuid.UUID
    resource: ResourceBrief
    user: UserBrief
    start_at: datetime
    end_at: datetime
    purpose: str
    attendees: int | None
    status: Literal["waiting", "offered", "accepted", "declined", "expired", "cancelled"]
    offered_at: datetime | None
    offer_expires_at: datetime | None
    booking_id: uuid.UUID | None
    created_at: datetime
    position: int | None = None


# ---------------------------------------------------------------- check-in


class CheckinVerify(InputModel):
    token: str = Field(min_length=10, max_length=100)


class CheckinOut(OutputModel):
    id: uuid.UUID
    booking_id: uuid.UUID
    checked_in_at: datetime
    method: Literal["qr", "manual"]
    resource: ResourceBrief
    user: UserBrief
    start_at: datetime
    end_at: datetime
    purpose: str


# ---------------------------------------------------------------- notifications


class NotificationOut(OutputModel):
    id: uuid.UUID
    type: str
    title: str
    body: str
    booking_id: uuid.UUID | None
    read_at: datetime | None
    created_at: datetime


class UnreadCount(OutputModel):
    count: int


# ---------------------------------------------------------------- analytics


class ResourceStat(OutputModel):
    resource_id: uuid.UUID
    name: str
    bookings: int
    booked_hours: float
    utilisation_percent: float


class HourStat(OutputModel):
    hour: int
    bookings: int


class DayStat(OutputModel):
    date: date
    bookings: int


class WeekStat(OutputModel):
    week_start: date
    bookings: int


class AnalyticsOut(OutputModel):
    period_from: datetime = Field(alias="from")
    period_to: datetime = Field(alias="to")
    timezone: str
    total_resources: int
    active_resources: int
    total_bookings: int
    by_status: dict[str, int]
    pending_approvals: int
    cancellation_rate_percent: float
    no_show_rate_percent: float
    utilisation_percent: float
    top_resources: list[ResourceStat]
    resources: list[ResourceStat]
    peak_hours: list[HourStat]
    daily: list[DayStat]
    weekly: list[WeekStat]
    cached: bool


# ---------------------------------------------------------------- audit


class AuditOut(OutputModel):
    id: int
    action: str
    entity_type: str
    entity_id: str | None
    details: dict[str, Any]
    ip_address: str | None
    created_at: datetime
    actor: UserBrief | None = None
