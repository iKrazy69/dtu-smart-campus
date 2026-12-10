"""Email task: sends the email for one notification row (the outbox pattern)."""

import logging
import uuid

from sqlalchemy import select

from app.db.session import SessionLocal
from app.models import Notification, User
from app.services.email import send_email
from app.tasks.celery_app import celery_app

logger = logging.getLogger(__name__)

MAX_ATTEMPTS = 5


def deliver(notification_id: uuid.UUID) -> str:
    """Send one notification email. Returns the final email_status. Safe to call twice."""
    with SessionLocal() as db:
        # SKIP LOCKED: if another worker is sending this one right now, leave it alone.
        notification = db.scalars(
            select(Notification)
            .where(Notification.id == notification_id)
            .with_for_update(skip_locked=True)
        ).first()
        if notification is None or notification.email_status != "pending":
            return notification.email_status if notification else "missing"
        user = db.get(User, notification.user_id)
        if user is None or not user.is_active:
            notification.email_status = "skipped"
            db.commit()
            return "skipped"
        try:
            send_email(to=user.email, subject=notification.title, body=notification.body)
            notification.email_status = "sent"
        except Exception:
            logger.exception("Email for notification %s failed", notification_id)
            notification.email_attempts += 1
            if notification.email_attempts >= MAX_ATTEMPTS:
                notification.email_status = "failed"
        db.commit()
        return notification.email_status


@celery_app.task(name="notifications.send_email")
def send_notification_email(notification_id: str) -> str:
    return deliver(uuid.UUID(notification_id))
