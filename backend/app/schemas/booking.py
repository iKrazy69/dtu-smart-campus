import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import AwareDatetime, Field, model_validator

from app.schemas.common import InputModel, OutputModel

BookingStatus = Literal["pending", "confirmed", "rejected", "cancelled", "completed", "no_show"]
SlotStatus = Literal["available", "booked", "mine", "blocked", "held", "past"]


class BookingCreate(InputModel):
    resource_id: uuid.UUID
    start_at: AwareDatetime
    end_at: AwareDatetime
    purpose: str = Field(min_length=3, max_length=500)
    attendees: int | None = Field(default=None, ge=1, le=10000)

    @model_validator(mode="after")
    def range_valid(self) -> "BookingCreate":
        if self.end_at <= self.start_at:
            raise ValueError("end_at must be after start_at")
        return self


class CancelIn(InputModel):
    reason: str | None = Field(default=None, max_length=500)


class DecisionIn(InputModel):
    note: str | None = Field(default=None, max_length=500)


class ResourceBrief(OutputModel):
    id: uuid.UUID
    name: str
    building: str | None
    location: str | None


class UserBrief(OutputModel):
    id: uuid.UUID
    full_name: str
    email: str


class BookingOut(OutputModel):
    id: uuid.UUID
    resource: ResourceBrief
    user: UserBrief
    start_at: datetime
    end_at: datetime
    purpose: str
    attendees: int | None
    status: BookingStatus
    decision_note: str | None
    decided_at: datetime | None
    cancellation_reason: str | None
    cancelled_at: datetime | None
    created_at: datetime
    checked_in_at: datetime | None = None
    can_cancel: bool = False
    can_review: bool = False
    has_qr: bool = False


class SlotOut(OutputModel):
    start_at: datetime
    end_at: datetime
    status: SlotStatus


class AvailabilityOut(OutputModel):
    resource_id: uuid.UUID
    date: date
    timezone: str
    closed: bool
    open_at: datetime | None
    close_at: datetime | None
    slot_minutes: int
    min_duration_minutes: int
    max_duration_minutes: int
    buffer_minutes: int
    requires_approval: bool
    slots: list[SlotOut]
