"""Celery: runs slow or scheduled work outside the request.

Start a worker (with the scheduler "beat" built in, fine for one instance):
    uv run celery -A app.tasks.celery_app worker -B --loglevel=info

Redis is the broker (the queue). Task results are not stored: every task writes
what it did to PostgreSQL instead.
"""

from celery import Celery

from app.core.config import get_settings

settings = get_settings()

celery_app = Celery("smart_campus", broker=settings.celery_broker_url)
celery_app.conf.update(
    include=["app.tasks.email", "app.tasks.jobs"],
    task_ignore_result=True,
    task_always_eager=settings.celery_task_always_eager,
    task_eager_propagates=False,
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    timezone="UTC",
    enable_utc=True,
    broker_connection_retry_on_startup=True,
    broker_transport_options={"socket_connect_timeout": 2, "socket_timeout": 2},
    task_publish_retry_policy={"max_retries": 1, "interval_start": 0, "interval_step": 0.2},
    beat_schedule={
        "send-reminders": {"task": "jobs.send_reminders", "schedule": 60.0},
        "mark-no-shows": {"task": "jobs.mark_no_shows", "schedule": 60.0},
        "mark-completed": {"task": "jobs.mark_completed", "schedule": 300.0},
        "reject-stale-pending": {"task": "jobs.reject_stale_pending", "schedule": 300.0},
        "process-waitlists": {"task": "jobs.process_waitlists", "schedule": 60.0},
        "retry-pending-emails": {"task": "jobs.retry_pending_emails", "schedule": 120.0},
    },
)
