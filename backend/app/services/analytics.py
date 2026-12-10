"""Analytics dashboard, computed from real rows only.

Definitions (also shown in docs/learning/phase-7.md):
- A booking belongs to the period if its start time is inside [from, to).
- cancellation_rate = cancelled / all bookings in the period.
- no_show_rate      = no_show / (completed + no_show): of the bookings whose
                      attendance was decided, how many nobody turned up for.
- utilisation       = booked minutes / open minutes, per resource and overall.
                      Booked = confirmed, completed or no_show (time that was
                      held for someone). Open minutes come from the opening hours
                      of every day in the period, using custom weekday hours.
- peak hours, daily and weekly trends use the tenant's local time.

Results are cached in Redis for `analytics_cache_seconds` (60 s by default):
dashboards are read often and a minute-old figure is fine. If Redis is down
the numbers are simply computed every time.
"""

import contextlib
import hashlib
import json
import logging
import uuid
from collections import defaultdict
from datetime import date, datetime, time, timedelta
from typing import Any

from redis.exceptions import RedisError
from sqlalchemy import and_, case, func, literal, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import UnprocessableEntity
from app.core.redis import get_redis
from app.models import AvailabilitySchedule, Booking, Resource, Tenant, User
from app.services.scope import is_admin, managed_resource_ids
from app.utils.time import local_datetime, utcnow, zone

logger = logging.getLogger(__name__)

HELD_STATUSES = ("confirmed", "completed", "no_show")


def _open_minutes(
    resource: Resource,
    custom: dict[int, AvailabilitySchedule],
    start: datetime,
    end: datetime,
    tz_name: str,
) -> float:
    tz = zone(tz_name)
    total = 0.0
    day: date = start.astimezone(tz).date() - timedelta(days=1)
    last: date = end.astimezone(tz).date()
    while day <= last:
        row = custom.get(day.weekday())
        if row is not None:
            if row.is_closed or row.open_time is None or row.close_time is None:
                day += timedelta(days=1)
                continue
            opens_t, closes_t = row.open_time, row.close_time
        else:
            opens_t, closes_t = resource.opening_time, resource.closing_time
        opens = local_datetime(day, opens_t, tz)
        closes = local_datetime(day, closes_t, tz)
        overlap = (min(closes, end) - max(opens, start)).total_seconds() / 60
        if overlap > 0:
            total += overlap
        day += timedelta(days=1)
    return total


def default_range(tz_name: str) -> tuple[datetime, datetime]:
    """The last 30 local days, including today."""
    tz = zone(tz_name)
    today = utcnow().astimezone(tz).date()
    start = local_datetime(today - timedelta(days=29), time(0, 0), tz)
    end = local_datetime(today + timedelta(days=1), time(0, 0), tz)
    return start, end


def dashboard(
    db: Session, user: User, start: datetime | None, end: datetime | None
) -> dict[str, Any]:
    tenant = db.get(Tenant, user.tenant_id)
    tz_name = tenant.timezone if tenant else "UTC"
    if start is None or end is None:
        default_start, default_end = default_range(tz_name)
        start, end = start or default_start, end or default_end
    if end <= start:
        raise UnprocessableEntity("'to' must be after 'from'")
    if end - start > timedelta(days=366):
        raise UnprocessableEntity("The period can be at most 366 days")

    admin = is_admin(user)
    scope_ids = None if admin else sorted(managed_resource_ids(db, user))
    scope_key = (
        "all"
        if admin
        else hashlib.sha256(",".join(map(str, scope_ids or [])).encode()).hexdigest()[:16]
    )
    cache_key = f"analytics:{user.tenant_id}:{scope_key}:{start.isoformat()}:{end.isoformat()}"
    settings = get_settings()
    try:
        cached = get_redis().get(cache_key)
        if cached:
            return {**json.loads(cached), "cached": True}
    except RedisError:
        logger.warning("Analytics cache unavailable; computing without it")

    result = _compute(db, user.tenant_id, tz_name, scope_ids, start, end)
    with contextlib.suppress(RedisError):
        get_redis().setex(
            cache_key, settings.analytics_cache_seconds, json.dumps(result, default=str)
        )
    return {**result, "cached": False}


def _compute(
    db: Session,
    tenant_id: uuid.UUID,
    tz_name: str,
    scope_ids: list[uuid.UUID] | None,
    start: datetime,
    end: datetime,
) -> dict[str, Any]:
    resource_query = select(Resource).where(Resource.tenant_id == tenant_id)
    if scope_ids is not None:
        resource_query = resource_query.where(Resource.id.in_(scope_ids or [uuid.UUID(int=0)]))
    resources = list(db.scalars(resource_query))
    resource_ids = [r.id for r in resources] or [uuid.UUID(int=0)]

    in_period = and_(
        Booking.tenant_id == tenant_id,
        Booking.resource_id.in_(resource_ids),
        Booking.start_at >= start,
        Booking.start_at < end,
    )

    status_counts = dict(
        db.execute(
            select(Booking.status, func.count()).where(in_period).group_by(Booking.status)
        ).all()
    )
    total = sum(status_counts.values())
    decided = status_counts.get("completed", 0) + status_counts.get("no_show", 0)

    pending_now = (
        db.scalar(
            select(func.count())
            .select_from(Booking)
            .where(
                Booking.tenant_id == tenant_id,
                Booking.resource_id.in_(resource_ids),
                Booking.status == "pending",
                Booking.start_at > utcnow(),
            )
        )
        or 0
    )

    # Booked minutes per resource, clipped to the period.
    clipped_minutes = (
        func.extract(
            "epoch",
            func.least(Booking.end_at, literal(end))
            - func.greatest(Booking.start_at, literal(start)),
        )
        / 60
    )
    per_resource = {
        rid: (count, float(minutes or 0))
        for rid, count, minutes in db.execute(
            select(
                Booking.resource_id,
                func.count(),
                func.sum(case((Booking.status.in_(HELD_STATUSES), clipped_minutes), else_=0)),
            )
            .where(in_period, Booking.status.in_((*HELD_STATUSES, "pending")))
            .group_by(Booking.resource_id)
        ).all()
    }

    custom_hours: dict[uuid.UUID, dict[int, AvailabilitySchedule]] = defaultdict(dict)
    for row in db.scalars(
        select(AvailabilitySchedule).where(AvailabilitySchedule.resource_id.in_(resource_ids))
    ):
        custom_hours[row.resource_id][row.weekday] = row

    resource_rows = []
    total_booked = total_open = 0.0
    for resource in resources:
        count, booked = per_resource.get(resource.id, (0, 0.0))
        open_minutes = (
            _open_minutes(resource, custom_hours[resource.id], start, end, tz_name)
            if resource.status != "inactive"
            else 0.0
        )
        total_booked += booked
        total_open += open_minutes
        resource_rows.append(
            {
                "resource_id": resource.id,
                "name": resource.name,
                "bookings": count,
                "booked_hours": round(booked / 60, 1),
                "utilisation_percent": round(100 * booked / open_minutes, 1)
                if open_minutes
                else 0.0,
            }
        )
    resource_rows.sort(key=lambda r: (-r["bookings"], -r["booked_hours"], r["name"]))

    local_start = func.timezone(tz_name, Booking.start_at)
    hours = dict(
        db.execute(
            select(func.extract("hour", local_start).label("h"), func.count())
            .where(in_period, Booking.status.in_((*HELD_STATUSES, "pending")))
            .group_by("h")
        ).all()
    )
    peak_hours = [{"hour": h, "bookings": int(hours.get(h, 0))} for h in range(24)]

    daily = db.execute(
        select(func.date(local_start).label("d"), func.count())
        .where(in_period)
        .group_by("d")
        .order_by("d")
    ).all()
    weekly = db.execute(
        select(func.date(func.date_trunc("week", local_start)).label("w"), func.count())
        .where(in_period)
        .group_by("w")
        .order_by("w")
    ).all()

    return {
        "from": start.isoformat(),
        "to": end.isoformat(),
        "timezone": tz_name,
        "total_resources": len(resources),
        "active_resources": sum(1 for r in resources if r.status == "active"),
        "total_bookings": total,
        "by_status": {
            status: status_counts.get(status, 0)
            for status in ("pending", "confirmed", "completed", "no_show", "cancelled", "rejected")
        },
        "pending_approvals": pending_now,
        "cancellation_rate_percent": round(100 * status_counts.get("cancelled", 0) / total, 1)
        if total
        else 0.0,
        "no_show_rate_percent": round(100 * status_counts.get("no_show", 0) / decided, 1)
        if decided
        else 0.0,
        "utilisation_percent": round(100 * total_booked / total_open, 1) if total_open else 0.0,
        "top_resources": resource_rows[:10],
        "resources": resource_rows,
        "peak_hours": peak_hours,
        "daily": [{"date": str(d), "bookings": c} for d, c in daily],
        "weekly": [{"week_start": str(w), "bookings": c} for w, c in weekly],
    }
