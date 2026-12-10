import uuid
from datetime import datetime, time
from typing import Annotated, Literal

from pydantic import AwareDatetime, Field, StringConstraints, model_validator

from app.schemas.common import InputModel, OutputModel

CategoryName = Annotated[str, StringConstraints(min_length=1, max_length=100)]
ResourceName = Annotated[str, StringConstraints(min_length=1, max_length=150)]
Facility = Annotated[str, StringConstraints(min_length=1, max_length=100)]
ResourceStatus = Literal["active", "maintenance", "inactive"]


class CategoryIn(InputModel):
    name: CategoryName
    description: str | None = Field(default=None, max_length=1000)


class CategoryUpdate(InputModel):
    name: CategoryName | None = None
    description: str | None = Field(default=None, max_length=1000)


class CategoryOut(OutputModel):
    id: uuid.UUID
    name: str
    description: str | None


class ManagerBrief(OutputModel):
    id: uuid.UUID
    full_name: str
    email: str


class ResourceFields(InputModel):
    description: str | None = Field(default=None, max_length=2000)
    building: str | None = Field(default=None, max_length=150)
    location: str | None = Field(default=None, max_length=255)
    facilities: list[Facility] = Field(default_factory=list, max_length=30)
    requires_approval: bool = False
    max_duration_minutes: int | None = Field(default=None, ge=15, le=1440)
    buffer_minutes: int | None = Field(default=None, ge=0, le=240)
    advance_booking_days: int | None = Field(default=None, ge=1, le=365)
    cancellation_deadline_hours: int | None = Field(default=None, ge=0, le=168)


class ResourceCreate(ResourceFields):
    category_id: uuid.UUID
    name: ResourceName
    capacity: int = Field(ge=1, le=10000)
    status: ResourceStatus = "active"
    opening_time: time = time(8, 0)
    closing_time: time = time(20, 0)

    @model_validator(mode="after")
    def hours_valid(self) -> "ResourceCreate":
        if self.closing_time <= self.opening_time:
            raise ValueError("closing_time must be after opening_time")
        return self


class ResourceUpdate(InputModel):
    category_id: uuid.UUID | None = None
    name: ResourceName | None = None
    description: str | None = Field(default=None, max_length=2000)
    building: str | None = Field(default=None, max_length=150)
    location: str | None = Field(default=None, max_length=255)
    capacity: int | None = Field(default=None, ge=1, le=10000)
    facilities: list[Facility] | None = Field(default=None, max_length=30)
    status: ResourceStatus | None = None
    requires_approval: bool | None = None
    max_duration_minutes: int | None = Field(default=None, ge=15, le=1440)
    buffer_minutes: int | None = Field(default=None, ge=0, le=240)
    advance_booking_days: int | None = Field(default=None, ge=1, le=365)
    cancellation_deadline_hours: int | None = Field(default=None, ge=0, le=168)
    opening_time: time | None = None
    closing_time: time | None = None


class ResourceOut(OutputModel):
    id: uuid.UUID
    name: str
    description: str | None
    building: str | None
    location: str | None
    capacity: int
    facilities: list[str]
    status: ResourceStatus
    requires_approval: bool
    max_duration_minutes: int | None
    buffer_minutes: int | None
    advance_booking_days: int | None
    cancellation_deadline_hours: int | None
    opening_time: time
    closing_time: time
    category: CategoryOut
    managers: list[ManagerBrief] = []
    can_manage: bool = False


class ManagersPut(InputModel):
    user_ids: list[uuid.UUID] = Field(max_length=50)


class ScheduleDay(InputModel):
    weekday: int = Field(ge=0, le=6, description="0 = Monday ... 6 = Sunday")
    is_closed: bool = False
    open_time: time | None = None
    close_time: time | None = None

    @model_validator(mode="after")
    def hours_valid(self) -> "ScheduleDay":
        if not self.is_closed:
            if self.open_time is None or self.close_time is None:
                raise ValueError("open_time and close_time are required unless the day is closed")
            if self.close_time <= self.open_time:
                raise ValueError("close_time must be after open_time")
        return self


class SchedulePut(InputModel):
    days: list[ScheduleDay] = Field(max_length=7)

    @model_validator(mode="after")
    def unique_days(self) -> "SchedulePut":
        weekdays = [d.weekday for d in self.days]
        if len(weekdays) != len(set(weekdays)):
            raise ValueError("Each weekday may appear only once")
        return self


class ScheduleDayOut(OutputModel):
    weekday: int
    is_closed: bool
    open_time: time | None
    close_time: time | None
    custom: bool


class BlockCreate(InputModel):
    start_at: AwareDatetime
    end_at: AwareDatetime
    kind: Literal["maintenance", "blocked"] = "blocked"
    reason: str | None = Field(default=None, max_length=500)
    cancel_conflicting: bool = False

    @model_validator(mode="after")
    def range_valid(self) -> "BlockCreate":
        if self.end_at <= self.start_at:
            raise ValueError("end_at must be after start_at")
        return self


class BlockOut(OutputModel):
    id: uuid.UUID
    resource_id: uuid.UUID
    start_at: datetime
    end_at: datetime
    kind: str
    reason: str | None
    created_at: datetime
