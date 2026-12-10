"""In-app notifications.

`notify` only adds a row to the current transaction. The row doubles as an
email "outbox" entry (email_status = pending); emails are sent by Celery after
the transaction commits (see app/tasks).
"""

import logging
import uuid

from sqlalchemy import event, func, select, update
from sqlalchemy.orm import Session

from app.core.errors import NotFound
from app.models import Notification
from app.utils.time import utcnow

logger = logging.getLogger(__name__)

_PENDING_KEY = "notifications_to_email"


def notify(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    type: str,
    title: str,
    body: str,
    booking_id: uuid.UUID | None = None,
) -> Notification:
    notification = Notification(
        id=uuid.uuid4(),
        tenant_id=tenant_id,
        user_id=user_id,
        type=type,
        title=title,
        body=body,
        booking_id=booking_id,
    )
    db.add(notification)
    return notification


def list_for_user(
    db: Session, user_id: uuid.UUID, *, unread_only: bool, limit: int, offset: int
) -> tuple[list[Notification], int]:
    query = select(Notification).where(Notification.user_id == user_id)
    if unread_only:
        query = query.where(Notification.read_at.is_(None))
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(
        query.order_by(Notification.created_at.desc(), Notification.id).limit(limit).offset(offset)
    )
    return list(rows), total


def unread_count(db: Session, user_id: uuid.UUID) -> int:
    return (
        db.scalar(
            select(func.count())
            .select_from(Notification)
            .where(Notification.user_id == user_id, Notification.read_at.is_(None))
        )
        or 0
    )


def mark_read(db: Session, user_id: uuid.UUID, notification_id: uuid.UUID) -> Notification:
    notification = db.get(Notification, notification_id)
    if notification is None or notification.user_id != user_id:
        raise NotFound("Notification not found")
    if notification.read_at is None:
        notification.read_at = utcnow()
        db.commit()
    return notification


def mark_all_read(db: Session, user_id: uuid.UUID) -> int:
    result = db.execute(
        update(Notification)
        .where(Notification.user_id == user_id, Notification.read_at.is_(None))
        .values(read_at=utcnow())
    )
    db.commit()
    return result.rowcount or 0


# ---------------------------------------------------------------- email dispatch
#
# Emails are queued only AFTER the transaction commits. If we queued them
# earlier and the transaction then failed, users would get emails about
# bookings that do not exist. If Redis is down at that moment, the row simply
# stays email_status = "pending" and the retry job sends it later.


@event.listens_for(Session, "after_flush")
def _collect_new_notifications(session: Session, _context: object) -> None:
    new_ids = [obj.id for obj in session.new if isinstance(obj, Notification)]
    if new_ids:
        session.info.setdefault(_PENDING_KEY, []).extend(new_ids)


@event.listens_for(Session, "after_commit")
def _queue_emails_after_commit(session: Session) -> None:
    ids = session.info.pop(_PENDING_KEY, [])
    if ids:
        enqueue_emails(ids)


@event.listens_for(Session, "after_rollback")
def _forget_on_rollback(session: Session) -> None:
    session.info.pop(_PENDING_KEY, None)


def enqueue_emails(ids: list[uuid.UUID]) -> None:
    from app.tasks.email import send_notification_email

    for notification_id in ids:
        try:
            send_notification_email.delay(str(notification_id))
        except Exception:
            logger.warning(
                "Could not queue email for %s; the retry job will send it", notification_id
            )
