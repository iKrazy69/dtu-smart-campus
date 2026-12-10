# Phase 7 – Waitlist, QR check-in, notifications, background jobs, analytics, audit log

Goal: the features that make the platform more than a calendar: a fair queue for full slots, proof of attendance, messages that do not slow the API down, and numbers for admins.

(Built before the Phase 6 frontend so the frontend could use every API from the start.)

## 1. Run the worker

The API only *queues* work. A separate Celery worker does it. In a second terminal, from `backend/`:

```
uv run celery -A app.tasks.celery_app worker -B --loglevel=info
```

`-B` also starts "beat", the scheduler for periodic jobs. Run only one beat at a time (two would run every job twice; the jobs are idempotent, so nothing breaks, but it is wasted work). With `EMAIL_BACKEND=console` the emails are printed in this terminal.

## 2. Waitlist (`app/services/waitlist.py`)

| Endpoint | What |
|---|---|
| `POST /api/v1/waitlist` | Join for a time that is currently taken (409 if it is free: book it instead) |
| `GET /api/v1/waitlist/me` | Your entries with your queue position |
| `POST /api/v1/waitlist/{id}/accept` | Turn your offer into a booking |
| `POST /api/v1/waitlist/{id}/decline`, `DELETE /api/v1/waitlist/{id}` | Decline an offer or leave the queue |
| `GET /api/v1/waitlist` | Managers (own resources) and admins |

How a freed slot travels:

```
booking cancelled / rejected / block removed / offer declined or expired
  -> process_resource(resource)            (resource row locked)
       1. expire offers past their deadline, and entries whose time has passed
       2. walk the waiting entries in order (created_at, id)
       3. first entry whose whole range is free now -> status "offered",
          offer_expires_at = now + waitlist_offer_minutes, notify the user
  -> user accepts -> create_booking() with every normal check, entry -> "accepted"
```

Guarantees:
- **First come, first served.** Position = how many overlapping waiting entries were created earlier, plus one. It is computed, not stored, so it never goes stale.
- **Never one slot for two people.** A second exclusion constraint (`ex_waitlist_entries_one_offer`) refuses overlapping *offered* entries. A test runs `process_resource` in 4 threads at once and checks that exactly one offer exists.
- **An offer holds the slot.** While offered, the availability grid shows it as `held` to everyone else and the booking engine refuses it.
- **Accepting re-checks everything** (limits, hours, overlaps) through the same `create_booking`, in one transaction with marking the entry accepted.

## 3. QR check-in (`app/services/checkin.py`)

- Each confirmed booking gets `secrets.token_urlsafe(32)`: 256 random bits, impossible to guess.
- `GET /bookings/{id}/qr` returns an SVG (made with the `qrcode` library, no image libraries needed) to the booking's owner only. The QR contains just `https://<frontend>/manage/checkin?token=...`: no name, email or booking details.
- A manager scans it with any phone camera, the app's check-in page opens and calls `POST /checkin/verify`. The API checks: the token exists in the manager's own university, the manager manages that resource, the booking is confirmed, and check-in is open (from `checkin_opens_minutes_before` before the start until the end).
- **No double check-in:** `UNIQUE (booking_id)` on `checkins`. Two scans in the same instant: one succeeds, the other gets 409.
- `POST /bookings/{id}/checkin` is the manual fallback; `GET /checkins` lists recent check-ins.
- Trade-off: the token is stored in plain text (not hashed) so the student can open the QR again later. It is useless on its own: only managers of that resource can use it, and it is cleared when the booking ends.

## 4. Notifications and email (the outbox pattern)

1. Services call `notify(...)`, which adds a row to `notifications` **inside the same transaction** as the change (booking, cancellation, ...). `email_status = 'pending'`.
2. An SQLAlchemy `after_commit` event queues one Celery task per new notification. Only after commit: a rolled-back booking never sends an email.
3. The worker sends the email (`console` or `smtp` backend) and sets `sent`, or counts a failed attempt (after 5: `failed`). `SELECT ... FOR UPDATE SKIP LOCKED` stops two workers sending the same email.
4. If Redis was down at step 2, the row stays `pending`. The `retry_pending_emails` job picks it up later. The booking API never waits for email and never fails because of it.

In-app endpoints: `GET /notifications`, `GET /notifications/unread-count`, `POST /notifications/{id}/read`, `POST /notifications/read-all`.

## 5. Periodic jobs (`app/tasks/jobs.py`)

| Job | Every | Does |
|---|---|---|
| `send_reminders` | 1 min | Reminder `reminder_minutes_before` the start; `reminder_sent_at` stops repeats |
| `mark_no_shows` | 1 min | Confirmed, nobody checked in, start + grace passed → `no_show` |
| `mark_completed` | 5 min | Checked in and ended → `completed` |
| `reject_stale_pending` | 5 min | Still pending at its start time → `rejected` |
| `process_waitlists` | 1 min | Expire stale offers and move the queue |
| `retry_pending_emails` | 2 min | Re-queue emails stuck in `pending` |

Each job is a plain function `run_x(db, now)` (tested directly with a chosen time) wrapped in a Celery task. Each uses `FOR UPDATE SKIP LOCKED` and is idempotent.

## 6. Analytics (`GET /api/v1/analytics/dashboard?from=&to=`)

Admins see their whole university, managers only their resources. Default period: the last 30 local days. Definitions:

| Metric | Definition |
|---|---|
| total bookings | bookings whose start is in the period |
| cancellation rate | cancelled ÷ total |
| no-show rate | no-show ÷ (completed + no-show) |
| utilisation | booked minutes (confirmed, completed, no-show) ÷ open minutes (opening hours of each day, custom weekday hours included) |
| peak hours | bookings per local start hour |
| daily / weekly | bookings per local day / week |

`test_analytics_numbers_are_exact` creates four bookings by hand and checks every number (e.g. 3 booked hours in a 12-hour day = 25 % utilisation). Results are cached in Redis for 60 s (`cached: true` in the response); if Redis is down they are just computed.

## 7. Audit log

`GET /api/v1/audit-logs` (admin, `audit:read`) with filters for action, entity, actor and time. Entries are written in the same transaction as the change they describe.

## 8. Demo data

`uv run python -m app.seed` now also creates 5 categories, 9 resources (3 managed by `manager@dtu.example`, one needing approval, one with a buffer, a lab closed on Sundays) and about three weeks of made-up past and upcoming bookings, so the dashboards have something to show. It is clearly demo data, not real usage.

## 9. Interview questions

**1. How do you make sure a cancelled slot goes to the right waitlist user, and only one?**
On cancellation the service locks the resource row and walks waiting entries in creation order, offering the slot to the first one whose whole range is now free. The offer has a deadline. An exclusion constraint on offered entries makes overlapping offers impossible even if two processes run at once, and accepting goes through the normal booking engine, so every rule is checked again.

**2. Why send emails from a worker, and how do you avoid losing them?**
Email is slow and can fail; the booking API should answer in milliseconds whatever the mail server does. The notification row is written in the booking's transaction and acts as an outbox entry. After commit, a Celery task is queued; if queueing fails, a periodic job retries rows still marked pending. So an email is never sent for a booking that rolled back, and never silently lost when Redis is briefly down.

**3. What stops a QR code from being forged or reused?**
The token is 256 random bits, so it cannot be guessed. Verification requires a logged-in manager of that resource in the same university, a confirmed booking and an open time window. `UNIQUE (booking_id)` in the database makes a second check-in impossible. The QR holds no personal data.

**4. How are no-shows detected?**
A Celery beat job runs every minute: confirmed bookings with no check-in whose start plus the grace period has passed become `no_show`, and the user is notified. It uses `SKIP LOCKED` so two workers never process the same row, and it is idempotent.

**5. How do you know your analytics are right?**
Every metric has a written definition, the numbers come from SQL over real rows, and a test builds a tiny known dataset and asserts exact values for totals, rates, utilisation, peak hours and daily counts. Caching is short (60 s) and visible in the response.

## 10. How to explain this phase in an interview

"Cancellations trigger a waitlist pass that offers the slot to the first eligible person with an expiring offer, protected by a second exclusion constraint. Check-in uses random tokens in QR codes, verified server-side with a unique constraint against double check-in. Side effects use an outbox: notification rows in the same transaction, emails queued to Celery only after commit, and a retry job for anything left pending. Scheduled jobs mark no-shows, completions and expired requests. Analytics are defined precisely, tested with exact numbers, and cached briefly in Redis."
