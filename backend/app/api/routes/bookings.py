"""Booking endpoints and the availability calendar."""

import uuid
from datetime import date
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query, status
from fastapi.responses import StreamingResponse
from pydantic import AwareDatetime

from app.api.deps import ClientIP, CurrentUser, DbSession, require_permission
from app.core.config import get_settings
from app.core.permissions import Perm
from app.core.rate_limit import enforce_rate_limit
from app.models import User
from app.schemas.booking import (
    AvailabilityOut,
    BookingCreate,
    BookingOut,
    BookingStatus,
    CancelIn,
    DecisionIn,
)
from app.schemas.common import Page
from app.services import bookings as service
from app.services.availability import day_availability
from app.services.scope import get_visible_resource

router = APIRouter(prefix="/bookings", tags=["bookings"])
availability_router = APIRouter(prefix="/resources", tags=["availability"])

Booker = Annotated[User, Depends(require_permission(Perm.BOOKINGS_CREATE))]
Reviewer = Annotated[User, Depends(require_permission(Perm.BOOKINGS_REVIEW))]
Exporter = Annotated[User, Depends(require_permission(Perm.REPORTS_EXPORT))]
Reader = Annotated[User, Depends(require_permission(Perm.RESOURCES_READ))]


def _out(view: dict[str, Any]) -> BookingOut:
    return BookingOut.model_validate(view["booking"]).model_copy(
        update={k: v for k, v in view.items() if k != "booking"}
    )


def _outs(db, user: User, bookings) -> list[BookingOut]:
    return [_out(v) for v in service.booking_views(db, user, bookings)]


@availability_router.get("/{resource_id}/availability")
def availability(
    resource_id: uuid.UUID, user: Reader, db: DbSession, day: Annotated[date, Query(alias="date")]
) -> AvailabilityOut:
    """Slots for one local date: available, booked, mine, blocked, held (waitlist offer) or past."""
    resource = get_visible_resource(db, user, resource_id)
    return AvailabilityOut.model_validate(day_availability(db, user, resource, day))


@router.post("", status_code=status.HTTP_201_CREATED)
def create_booking(body: BookingCreate, user: Booker, db: DbSession, ip: ClientIP) -> BookingOut:
    settings = get_settings()
    enforce_rate_limit(
        f"booking:user:{user.id}", settings.booking_rate_limit, settings.booking_rate_window_seconds
    )
    booking = service.create_booking(
        db,
        user=user,
        resource_id=body.resource_id,
        start_at=body.start_at,
        end_at=body.end_at,
        purpose=body.purpose,
        attendees=body.attendees,
        ip=ip,
    )
    return _outs(db, user, [booking])[0]


@router.get("/me")
def my_bookings(
    user: CurrentUser,
    db: DbSession,
    scope: Literal["upcoming", "past", "all"] = "upcoming",
    status: BookingStatus | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> Page[BookingOut]:
    rows, total = service.list_my_bookings(
        db, user, scope=scope, status=status, limit=limit, offset=offset
    )
    return Page[BookingOut](items=_outs(db, user, rows), total=total, limit=limit, offset=offset)


@router.get("")
def list_bookings(
    user: Reviewer,
    db: DbSession,
    status: BookingStatus | None = None,
    resource_id: uuid.UUID | None = None,
    start: AwareDatetime | None = None,
    end: AwareDatetime | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> Page[BookingOut]:
    """Managers see bookings of their resources; admins see the whole university."""
    rows, total = service.list_bookings(
        db,
        user,
        status=status,
        resource_id=resource_id,
        start=start,
        end=end,
        limit=limit,
        offset=offset,
    )
    return Page[BookingOut](items=_outs(db, user, rows), total=total, limit=limit, offset=offset)


@router.get("/export.csv")
def export_bookings(
    user: Exporter,
    db: DbSession,
    start: AwareDatetime | None = None,
    end: AwareDatetime | None = None,
) -> StreamingResponse:
    return StreamingResponse(
        service.export_csv(db, user, start=start, end=end),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="bookings.csv"'},
    )


@router.get("/{booking_id}")
def get_booking(booking_id: uuid.UUID, user: CurrentUser, db: DbSession) -> BookingOut:
    return _outs(db, user, [service.get_booking_for(db, user, booking_id)])[0]


@router.post("/{booking_id}/cancel")
def cancel_booking(
    booking_id: uuid.UUID,
    user: CurrentUser,
    db: DbSession,
    ip: ClientIP,
    body: CancelIn | None = None,
) -> BookingOut:
    booking = service.cancel_booking(
        db, user=user, booking_id=booking_id, reason=body.reason if body else None, ip=ip
    )
    return _outs(db, user, [booking])[0]


@router.post("/{booking_id}/approve")
def approve_booking(
    booking_id: uuid.UUID,
    user: Reviewer,
    db: DbSession,
    ip: ClientIP,
    body: DecisionIn | None = None,
) -> BookingOut:
    booking = service.review_booking(
        db, user=user, booking_id=booking_id, approve=True, note=body.note if body else None, ip=ip
    )
    return _outs(db, user, [booking])[0]


@router.post("/{booking_id}/reject")
def reject_booking(
    booking_id: uuid.UUID,
    user: Reviewer,
    db: DbSession,
    ip: ClientIP,
    body: DecisionIn | None = None,
) -> BookingOut:
    booking = service.review_booking(
        db, user=user, booking_id=booking_id, approve=False, note=body.note if body else None, ip=ip
    )
    return _outs(db, user, [booking])[0]
