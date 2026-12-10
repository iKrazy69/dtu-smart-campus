"""QR check-in.

Each confirmed booking gets a random, unguessable token (32 bytes from
`secrets`). The QR code holds only a URL with that token: no name, no email, no
booking details. A manager scans it with any phone camera, which opens the
check-in page of our app; the app sends the token to the API, which checks:
  - the token belongs to a confirmed booking in the manager's university,
  - the manager manages that resource,
  - check-in is open (from N minutes before the start until the end),
  - nobody has checked in yet (also enforced by UNIQUE(booking_id) in checkins).
"""

import uuid
from datetime import datetime, timedelta

import qrcode
import qrcode.image.svg
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.core.config import get_settings
from app.core.errors import Conflict, Forbidden, NotFound
from app.models import Booking, CheckIn, Resource, User
from app.services import audit
from app.services.availability import resource_timezone
from app.services.notifications import notify
from app.services.policies import policy_for_resource
from app.services.scope import can_manage, is_admin, managed_resource_ids
from app.utils.time import to_utc, utcnow, zone


def checkin_url(token: str) -> str:
    return f"{get_settings().frontend_url.rstrip('/')}/manage/checkin?token={token}"


def qr_svg_for(db: Session, user: User, booking_id: uuid.UUID) -> str:
    booking = db.get(Booking, booking_id)
    if booking is None or booking.tenant_id != user.tenant_id or booking.user_id != user.id:
        raise NotFound("Booking not found")
    if booking.status != "confirmed" or not booking.checkin_token:
        raise Conflict("A QR code is only available for confirmed bookings")
    if booking.end_at <= utcnow():
        raise Conflict("This booking has ended")
    image = qrcode.make(
        checkin_url(booking.checkin_token),
        image_factory=qrcode.image.svg.SvgPathImage,
        box_size=10,
        border=2,
    )
    return image.to_string(encoding="unicode")


def _check_in(db: Session, user: User, booking: Booking, method: str, ip: str) -> CheckIn:
    if not can_manage(db, user, booking.resource_id):
        raise Forbidden("You do not manage this resource")
    if booking.status != "confirmed":
        raise Conflict(f"This booking is {booking.status.replace('_', ' ')}, not confirmed")
    resource = db.get(Resource, booking.resource_id)
    policy = policy_for_resource(db, resource)
    now = utcnow()
    opens = booking.start_at - timedelta(minutes=policy.checkin_opens_minutes_before)
    tz = zone(resource_timezone(db, resource))
    if now < opens:
        raise Conflict(f"Check-in opens at {opens.astimezone(tz):%d %b %H:%M}")
    if now >= booking.end_at:
        raise Conflict("This booking has already ended")

    existing = db.scalar(select(CheckIn).where(CheckIn.booking_id == booking.id))
    if existing is not None:
        raise Conflict(f"Already checked in at {existing.checked_in_at.astimezone(tz):%H:%M}")
    checkin = CheckIn(
        id=uuid.uuid4(),
        tenant_id=booking.tenant_id,
        booking_id=booking.id,
        verified_by=user.id,
        method=method,
    )
    db.add(checkin)
    try:
        db.flush()
    except IntegrityError:
        # Two scans at the same moment: UNIQUE(booking_id) lets only one through.
        db.rollback()
        raise Conflict("Already checked in")
    notify(
        db,
        tenant_id=booking.tenant_id,
        user_id=booking.user_id,
        type="checked_in",
        title=f"Checked in: {resource.name}",
        body=f"Your attendance for {resource.name} was recorded at {now.astimezone(tz):%H:%M}.",
        booking_id=booking.id,
    )
    audit.record(
        db,
        tenant_id=booking.tenant_id,
        actor_id=user.id,
        action="booking.checked_in",
        entity_type="booking",
        entity_id=booking.id,
        details={"method": method},
        ip=ip,
    )
    db.commit()
    return checkin


def verify_token(db: Session, *, user: User, token: str, ip: str) -> tuple[Booking, CheckIn]:
    booking = db.scalars(
        select(Booking).where(Booking.checkin_token == token, Booking.tenant_id == user.tenant_id)
    ).first()
    if booking is None:
        raise NotFound("This QR code is not valid")
    return booking, _check_in(db, user, booking, "qr", ip)


def manual_checkin(
    db: Session, *, user: User, booking_id: uuid.UUID, ip: str
) -> tuple[Booking, CheckIn]:
    booking = db.get(Booking, booking_id)
    # Like every other booking endpoint: bookings you cannot manage look missing.
    if (
        booking is None
        or booking.tenant_id != user.tenant_id
        or not can_manage(db, user, booking.resource_id)
    ):
        raise NotFound("Booking not found")
    return booking, _check_in(db, user, booking, "manual", ip)


def list_checkins(
    db: Session,
    user: User,
    *,
    resource_id: uuid.UUID | None,
    start: datetime | None,
    end: datetime | None,
    limit: int,
) -> list[tuple[CheckIn, Booking]]:
    query = (
        select(CheckIn, Booking)
        .join(Booking, Booking.id == CheckIn.booking_id)
        .where(CheckIn.tenant_id == user.tenant_id)
        .options(selectinload(Booking.resource), selectinload(Booking.user))
    )
    if not is_admin(user):
        managed = managed_resource_ids(db, user)
        query = query.where(Booking.resource_id.in_(managed or {uuid.UUID(int=0)}))
    if resource_id:
        query = query.where(Booking.resource_id == resource_id)
    if start:
        query = query.where(CheckIn.checked_in_at >= to_utc(start))
    if end:
        query = query.where(CheckIn.checked_in_at < to_utc(end))
    rows = db.execute(query.order_by(CheckIn.checked_in_at.desc()).limit(limit)).all()
    return [(c, b) for c, b in rows]
