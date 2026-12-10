"""Waitlist, QR check-in, notifications, analytics and audit log endpoints."""

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Response, status
from pydantic import AwareDatetime
from sqlalchemy import func, select

from app.api.deps import ClientIP, CurrentUser, DbSession, require_permission
from app.core.permissions import Perm
from app.models import AuditLog, Booking, CheckIn, User
from app.schemas.booking import BookingOut, ResourceBrief, UserBrief
from app.schemas.common import Page
from app.schemas.extra import (
    AnalyticsOut,
    AuditOut,
    CheckinOut,
    CheckinVerify,
    NotificationOut,
    UnreadCount,
    WaitlistJoin,
    WaitlistOut,
)
from app.services import analytics, checkin, notifications, waitlist
from app.services import bookings as booking_service

Joiner = Annotated[User, Depends(require_permission(Perm.WAITLIST_JOIN))]
Reviewer = Annotated[User, Depends(require_permission(Perm.BOOKINGS_REVIEW))]
Verifier = Annotated[User, Depends(require_permission(Perm.CHECKIN_VERIFY))]
Analyst = Annotated[User, Depends(require_permission(Perm.ANALYTICS_VIEW))]
Auditor = Annotated[User, Depends(require_permission(Perm.AUDIT_READ))]

waitlist_router = APIRouter(prefix="/waitlist", tags=["waitlist"])
checkin_router = APIRouter(tags=["check-in"])
notifications_router = APIRouter(prefix="/notifications", tags=["notifications"])
analytics_router = APIRouter(prefix="/analytics", tags=["analytics"])
audit_router = APIRouter(prefix="/audit-logs", tags=["audit"])


# ---------------------------------------------------------------- waitlist


def _waitlist_out(view: dict[str, Any]) -> WaitlistOut:
    entry = view["entry"]
    return WaitlistOut.model_validate(
        {
            **{
                c.name: getattr(entry, c.name)
                for c in entry.__table__.columns
                if c.name != "period"
            },
            "resource": ResourceBrief.model_validate(view["resource"]),
            "user": UserBrief.model_validate(view["user"]),
            "position": view["position"],
        }
    )


def _waitlist_outs(db, entries) -> list[WaitlistOut]:
    return [_waitlist_out(v) for v in waitlist.entry_views(db, entries)]


@waitlist_router.post("", status_code=status.HTTP_201_CREATED)
def join_waitlist(body: WaitlistJoin, user: Joiner, db: DbSession, ip: ClientIP) -> WaitlistOut:
    """Queue for a time that is currently taken. You get an offer if it frees up."""
    entry = waitlist.join(
        db,
        user=user,
        resource_id=body.resource_id,
        start_at=body.start_at,
        end_at=body.end_at,
        purpose=body.purpose,
        attendees=body.attendees,
        ip=ip,
    )
    return _waitlist_outs(db, [entry])[0]


@waitlist_router.get("/me")
def my_waitlist(
    user: CurrentUser, db: DbSession, include_closed: bool = False
) -> list[WaitlistOut]:
    return _waitlist_outs(db, waitlist.list_mine(db, user, include_closed=include_closed))


@waitlist_router.get("")
def staff_waitlist(
    user: Reviewer,
    db: DbSession,
    resource_id: uuid.UUID | None = None,
    status: str | None = Query(default=None, max_length=20),
) -> list[WaitlistOut]:
    return _waitlist_outs(db, waitlist.list_staff(db, user, resource_id=resource_id, status=status))


@waitlist_router.post("/{entry_id}/accept", status_code=status.HTTP_201_CREATED)
def accept_offer(entry_id: uuid.UUID, user: Joiner, db: DbSession, ip: ClientIP) -> BookingOut:
    booking = waitlist.accept(db, user=user, entry_id=entry_id, ip=ip)
    view = booking_service.booking_views(db, user, [booking])[0]
    return BookingOut.model_validate(booking).model_copy(
        update={k: v for k, v in view.items() if k != "booking"}
    )


@waitlist_router.post("/{entry_id}/decline")
def decline_offer(
    entry_id: uuid.UUID, user: CurrentUser, db: DbSession, ip: ClientIP
) -> WaitlistOut:
    return _waitlist_outs(db, [waitlist.leave(db, user=user, entry_id=entry_id, ip=ip)])[0]


@waitlist_router.delete("/{entry_id}", status_code=status.HTTP_204_NO_CONTENT)
def leave_waitlist(entry_id: uuid.UUID, user: CurrentUser, db: DbSession, ip: ClientIP) -> None:
    waitlist.leave(db, user=user, entry_id=entry_id, ip=ip)


# ---------------------------------------------------------------- check-in


def _checkin_out(entry: CheckIn, booking: Booking) -> CheckinOut:
    return CheckinOut(
        id=entry.id,
        booking_id=booking.id,
        checked_in_at=entry.checked_in_at,
        method=entry.method,
        resource=ResourceBrief.model_validate(booking.resource),
        user=UserBrief.model_validate(booking.user),
        start_at=booking.start_at,
        end_at=booking.end_at,
        purpose=booking.purpose,
    )


@checkin_router.get(
    "/bookings/{booking_id}/qr",
    response_class=Response,
    responses={200: {"content": {"image/svg+xml": {}}}},
)
def booking_qr(booking_id: uuid.UUID, user: CurrentUser, db: DbSession) -> Response:
    """QR code (SVG) for your own confirmed booking. It contains only a check-in link."""
    svg = checkin.qr_svg_for(db, user, booking_id)
    return Response(
        content=svg, media_type="image/svg+xml", headers={"Cache-Control": "no-store, private"}
    )


@checkin_router.post("/checkin/verify")
def verify_checkin(body: CheckinVerify, user: Verifier, db: DbSession, ip: ClientIP) -> CheckinOut:
    booking, entry = checkin.verify_token(db, user=user, token=body.token, ip=ip)
    return _checkin_out(entry, booking)


@checkin_router.post("/bookings/{booking_id}/checkin")
def manual_checkin(
    booking_id: uuid.UUID, user: Verifier, db: DbSession, ip: ClientIP
) -> CheckinOut:
    booking, entry = checkin.manual_checkin(db, user=user, booking_id=booking_id, ip=ip)
    return _checkin_out(entry, booking)


@checkin_router.get("/checkins")
def list_checkins(
    user: Verifier,
    db: DbSession,
    resource_id: uuid.UUID | None = None,
    start: AwareDatetime | None = None,
    end: AwareDatetime | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[CheckinOut]:
    rows = checkin.list_checkins(
        db, user, resource_id=resource_id, start=start, end=end, limit=limit
    )
    return [_checkin_out(c, b) for c, b in rows]


# ---------------------------------------------------------------- notifications


@notifications_router.get("")
def list_notifications(
    user: CurrentUser,
    db: DbSession,
    unread_only: bool = False,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> Page[NotificationOut]:
    rows, total = notifications.list_for_user(
        db, user.id, unread_only=unread_only, limit=limit, offset=offset
    )
    return Page[NotificationOut](
        items=[NotificationOut.model_validate(n) for n in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@notifications_router.get("/unread-count")
def unread_count(user: CurrentUser, db: DbSession) -> UnreadCount:
    return UnreadCount(count=notifications.unread_count(db, user.id))


@notifications_router.post("/read-all")
def read_all(user: CurrentUser, db: DbSession) -> UnreadCount:
    notifications.mark_all_read(db, user.id)
    return UnreadCount(count=0)


@notifications_router.post("/{notification_id}/read")
def read_one(notification_id: uuid.UUID, user: CurrentUser, db: DbSession) -> NotificationOut:
    return NotificationOut.model_validate(notifications.mark_read(db, user.id, notification_id))


# ---------------------------------------------------------------- analytics


@analytics_router.get("/dashboard", response_model_by_alias=True)
def analytics_dashboard(
    user: Analyst,
    db: DbSession,
    period_from: Annotated[AwareDatetime | None, Query(alias="from")] = None,
    period_to: Annotated[AwareDatetime | None, Query(alias="to")] = None,
) -> AnalyticsOut:
    """Admins: the whole university. Managers: only their resources. Default: last 30 days."""
    return AnalyticsOut.model_validate(analytics.dashboard(db, user, period_from, period_to))


# ---------------------------------------------------------------- audit log


@audit_router.get("")
def list_audit_logs(
    user: Auditor,
    db: DbSession,
    action: Annotated[str | None, Query(max_length=100)] = None,
    entity_type: Annotated[str | None, Query(max_length=50)] = None,
    entity_id: Annotated[str | None, Query(max_length=64)] = None,
    actor_id: uuid.UUID | None = None,
    start: AwareDatetime | None = None,
    end: AwareDatetime | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> Page[AuditOut]:
    query = select(AuditLog).where(AuditLog.tenant_id == user.tenant_id)
    if action:
        query = query.where(AuditLog.action == action)
    if entity_type:
        query = query.where(AuditLog.entity_type == entity_type)
    if entity_id:
        query = query.where(AuditLog.entity_id == entity_id)
    if actor_id:
        query = query.where(AuditLog.actor_user_id == actor_id)
    if start:
        query = query.where(AuditLog.created_at >= start)
    if end:
        query = query.where(AuditLog.created_at < end)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = list(
        db.scalars(
            query.order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
            .limit(limit)
            .offset(offset)
        )
    )
    actor_ids = {r.actor_user_id for r in rows if r.actor_user_id}
    actors = {
        u.id: u
        for u in db.scalars(select(User).where(User.id.in_(actor_ids or {uuid.UUID(int=0)})))
    }
    items = [
        AuditOut(
            id=r.id,
            action=r.action,
            entity_type=r.entity_type,
            entity_id=r.entity_id,
            details=r.details or {},
            ip_address=str(r.ip_address) if r.ip_address else None,
            created_at=r.created_at,
            actor=UserBrief.model_validate(actors[r.actor_user_id])
            if r.actor_user_id in actors
            else None,
        )
        for r in rows
    ]
    return Page[AuditOut](items=items, total=total, limit=limit, offset=offset)
