from datetime import datetime
from typing import Literal

from pydantic import Field, model_validator

from app.schemas.common import InputModel, OutputModel


class PolicyOut(OutputModel):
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
    updated_at: datetime


class PolicyUpdate(InputModel):
    max_duration_minutes: int | None = Field(default=None, ge=15, le=1440)
    min_duration_minutes: int | None = Field(default=None, ge=5, le=1440)
    advance_booking_days: int | None = Field(default=None, ge=1, le=365)
    cancellation_deadline_hours: int | None = Field(default=None, ge=0, le=168)
    buffer_minutes: int | None = Field(default=None, ge=0, le=240)
    slot_minutes: Literal[5, 10, 15, 20, 30, 60] | None = None
    max_active_bookings_per_user: int | None = Field(default=None, ge=1, le=100)
    waitlist_offer_minutes: int | None = Field(default=None, ge=5, le=1440)
    checkin_grace_minutes: int | None = Field(default=None, ge=0, le=240)
    checkin_opens_minutes_before: int | None = Field(default=None, ge=0, le=240)
    reminder_minutes_before: int | None = Field(default=None, ge=0, le=1440)

    @model_validator(mode="after")
    def min_le_max(self) -> "PolicyUpdate":
        if (
            self.min_duration_minutes is not None
            and self.max_duration_minutes is not None
            and self.min_duration_minutes > self.max_duration_minutes
        ):
            raise ValueError("min_duration_minutes cannot be larger than max_duration_minutes")
        return self
