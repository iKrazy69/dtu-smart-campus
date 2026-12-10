"""Periodic jobs, run by Celery beat (schedule in celery_app.py).

Each job is a plain function `run_*(db, now)` that returns how many rows it
changed, so tests can call it directly with a chosen time, plus a thin Celery
task wrapper. Every job is idempotent: running it twice changes nothing more.
"""

import logging
from datetime import datetime, timedelta

from sqlalchemy import exists, func, select
from sqlalchemy.orm import Session

from app.db.session import SessionLocal
from app.models import Booking, BookingPolicy, CheckIn, Notification, Resource
from app.services import audit
from app.services.availability import resource_timezone
from app.services.notifications import notify
from app.tasks.celery_app import celery_app
from app.utils.time import utcnow, zone

logger = logging.getLogger(__name__)


def _minutes(column):
    return func.make_interval(0, 0, 0, 0, 0, column)


def _when(db: Session, booking: Booking, resource: Resource) -> str:
    tz = zone(resource_timezone(db, resource))
    return f"{booking.start_at.astimezone(tz):%d %b %Y, %H:%M}"


def run_send_reminders(db: Session, now: datetime) -> int:
    rows = db.execute(
        select(Booking, Resource)
        .join(Resource, Resource.id == Booking.resource_id)
        .join(BookingPolicy, BookingPolicy.tenant_id == Booking.tenant_id)
        .where(
            Booking.status == "confirmed",
            Booking.reminder_sent_at.is_(None),
            Booking.start_at > now,
            Booking.start_at <= now + _minutes(BookingPolicy.reminder_minutes_before),
        )
        .with_for_update(of=Booking, skip_locked=True)
    ).all()
    for booking, resource in rows:
        booking.reminder_sent_at = now
        notify(
            db,
            tenant_id=booking.tenant_id,
            user_id=booking.user_id,
            type="booking_reminder",
            title=f"Reminder: {resource.name} soon",
            body=f"Your booking of {resource.name} starts at {_when(db, booking, resource)}. "
            "Show your QR code to check in.",
            booking_id=booking.id,
        )
    db.commit()
    return len(rows)


def run_mark_no_shows(db: Session, now: datetime) -> int:
    rows = db.execute(
        select(Booking, Resource)
        .join(Resource, Resource.id == Booking.resource_id)
        .join(BookingPolicy, BookingPolicy.tenant_id == Booking.tenant_id)
        .where(
            Booking.status == "confirmed",
            Booking.start_at + _minutes(BookingPolicy.checkin_grace_minutes) < now,
            ~exists().where(CheckIn.booking_id == Booking.id),
        )
        .with_for_update(of=Booking, skip_locked=True)
    ).all()
    for booking, resource in rows:
        booking.status = "no_show"
        booking.checkin_token = None
        notify(
            db,
            tenant_id=booking.tenant_id,
            user_id=booking.user_id,
            type="booking_no_show",
            title=f"Marked as no-show: {resource.name}",
            body=f"Nobody checked in for your booking of {resource.name} on "
            f"{_when(db, booking, resource)}, so it was marked as a no-show.",
            booking_id=booking.id,
        )
        audit.record(
            db,
            tenant_id=booking.tenant_id,
            actor_id=None,
            action="booking.no_show",
            entity_type="booking",
            entity_id=booking.id,
        )
    db.commit()
    return len(rows)


def run_mark_completed(db: Session, now: datetime) -> int:
    rows = db.scalars(
        select(Booking)
        .where(
            Booking.status == "confirmed",
            Booking.end_at <= now,
            exists().where(CheckIn.booking_id == Booking.id),
        )
        .with_for_update(skip_locked=True)
    ).all()
    for booking in rows:
        booking.status = "completed"
        booking.checkin_token = None
    db.commit()
    return len(rows)


def run_reject_stale_pending(db: Session, now: datetime) -> int:
    rows = db.execute(
        select(Booking, Resource)
        .join(Resource, Resource.id == Booking.resource_id)
        .where(Booking.status == "pending", Booking.start_at <= now)
        .with_for_update(of=Booking, skip_locked=True)
    ).all()
    for booking, resource in rows:
        booking.status = "rejected"
        booking.decided_at = now
        booking.decision_note = "Not reviewed before the start time"
        notify(
            db,
            tenant_id=booking.tenant_id,
            user_id=booking.user_id,
            type="booking_rejected",
            title=f"Request expired: {resource.name}",
            body=f"Your request for {resource.name} on {_when(db, booking, resource)} "
            "was not reviewed before it started.",
            booking_id=booking.id,
        )
    db.commit()
    return len(rows)


def run_process_waitlists(db: Session) -> int:
    from app.services import waitlist

    offers = 0
    for tenant_id, resource_id in waitlist.resources_needing_processing(db):
        offers += waitlist.process_resource(db, tenant_id, resource_id)
    return offers


def run_retry_pending_emails(db: Session, now: datetime) -> int:
    from app.tasks.email import MAX_ATTEMPTS, send_notification_email

    ids = db.scalars(
        select(Notification.id)
        .where(
            Notification.email_status == "pending",
            Notification.email_attempts < MAX_ATTEMPTS,
            Notification.created_at < now - timedelta(minutes=2),
        )
        .order_by(Notification.created_at)
        .limit(200)
    ).all()
    for notification_id in ids:
        send_notification_email.delay(str(notification_id))
    return len(ids)


def _run(name: str, fn, *args) -> int:
    with SessionLocal() as db:
        count = fn(db, *args)
    if count:
        logger.info("%s: %d row(s)", name, count)
    return count


@celery_app.task(name="jobs.send_reminders")
def send_reminders() -> int:
    return _run("send_reminders", run_send_reminders, utcnow())


@celery_app.task(name="jobs.mark_no_shows")
def mark_no_shows() -> int:
    return _run("mark_no_shows", run_mark_no_shows, utcnow())


@celery_app.task(name="jobs.mark_completed")
def mark_completed() -> int:
    return _run("mark_completed", run_mark_completed, utcnow())


@celery_app.task(name="jobs.reject_stale_pending")
def reject_stale_pending() -> int:
    return _run("reject_stale_pending", run_reject_stale_pending, utcnow())


@celery_app.task(name="jobs.process_waitlists")
def process_waitlists() -> int:
    return _run("process_waitlists", run_process_waitlists)


@celery_app.task(name="jobs.retry_pending_emails")
def retry_pending_emails() -> int:
    return _run("retry_pending_emails", run_retry_pending_emails, utcnow())
