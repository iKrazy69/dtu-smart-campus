# Testing

## How to run

Backend (needs PostgreSQL and Redis running; uses the `smartcampus_test` database and Redis db 15, never your real data):

```
cd backend
```

```
uv run pytest
```

With a coverage report:

```
uv run pytest --cov=app --cov-report=term
```

Frontend:

```
cd frontend
```

```
npm test
```

Linters: `uv run ruff check .` and `uv run ruff format --check .` in `backend/`, `npm run lint` in `frontend/`. GitHub Actions runs all of these on every push (`.github/workflows/ci.yml`).

## What is covered

| Suite | Tests | What it proves |
|---|---|---|
| `test_database_constraints.py` | 20 | PostgreSQL itself refuses overlaps, cross-tenant links, double check-ins, overlapping waitlist offers; migrations go up, down and up again |
| `test_auth.py` | 39 | Register, login, 8 kinds of bad token, refresh rotation and theft detection, CSRF, logout, rate limits |
| `test_users_rbac.py` | 13 | Admin-only user management, tenant scoping, deactivation and role changes take effect at once |
| `test_resources.py` | 21 | Categories, resources, managers, weekly hours, blocks (with and without clashing bookings), policies |
| `test_bookings.py` | 28 | Availability grid, every booking rule, buffers, approvals, cancellation deadlines, visibility, CSV export, two concurrency tests |
| `test_engagement.py` | 20 | Waitlist (offers, decline, expiry, concurrent processing), QR check-in, background jobs, email outbox, notifications, exact analytics numbers, audit log |
| `test_security.py` | 29 | Attack sweeps: student vs 24 staff/admin endpoints, manager vs admin endpoints, 22 cross-tenant probes, other users' data, garbage input, NUL bytes, injection strings, XSS payloads, oversized bodies, booking flood, CORS, cookie flags |
| `test_health.py`, `test_config.py` | 13 | Health checks, request ids, security headers, safe 500s, production settings checks, startup with Sentry enabled |
| **Backend total** | **183** | |
| Frontend (Vitest + React Testing Library) | 33 | Slot selection, time zones, the refresh interceptor, route guards, login page, booking card, slot grid |

Measured results (11 Dec 2026, Linux cloud workspace, PostgreSQL 16.15, Redis, Python 3.12, the exact locked package versions): **183 backend tests pass; line coverage of `app/` is 92 %** (`pytest --cov`). The 84 tests that existed after Phase 3 were also run on the owner's MacBook with PostgreSQL 17 and passed. The 33 frontend tests pass.

## The concurrency tests

Double booking is the core risk, so it is tested at three levels:

1. **Database only** (`test_simultaneous_conflicting_inserts_only_one_wins`): 20 threads insert the same slot with raw SQL at the same instant. Exactly one row survives. Losers fail with `23P01` (exclusion violation) or `40P01` (deadlock detected), both of which keep the data correct.
2. **Service** (`test_simultaneous_bookings_through_the_service`): 10 threads, each with its own session, call `create_booking` together. Exactly 1 created and 9 conflicts.
3. **HTTP API** (`test_simultaneous_bookings_through_the_api`): 8 clients send `POST /bookings` together. One `201`, seven `409`.

Plus `test_concurrent_processing_never_double_offers` for the waitlist (4 threads, one offer).

## How the test setup works

- `tests/conftest.py` points the app at the test database **before** importing it, checks the database name ends in `_test`, and runs the real Alembic migrations (up, down, up).
- After each test every table except roles and permissions is truncated, and Redis db 15 is flushed. Tests do not depend on each other.
- Celery runs in "eager" mode, so emails are "sent" (to the log) inside the test.
- Argon2 uses a cheap setting in tests only (the suite went from about 90 s to about 20 s on the test machine). Production keeps the strong default.
- `tests/factories.py` creates tenants, users, resources and bookings with sensible defaults; `token_headers()` makes a token directly so concurrency tests do not hit the login rate limit.

## Things found and fixed by testing

- Without the row lock, racing inserts sometimes end as deadlocks rather than constraint errors. The service now locks the resource row first and also turns `40P01` into 409.
- Search text containing `%` or `_` acted as a wildcard; LIKE patterns are now escaped.
- Text containing a NUL byte reached PostgreSQL and caused a 500; it is now refused with 400/422.
- Rate-limit tests could fail if the clock crossed a minute boundary mid-test; they now freeze the clock.
- Installing only the production packages (as the Docker image does) showed the Celery worker could not start: the Redis transport needs `packaging`, which only came in with the test tools. The dependency is now `celery[redis]`.
- Sentry SDK 3 removed an option the app passed at startup; with `SENTRY_DSN` set, the API would not start. Fixed, and a test now starts the app with Sentry on.

## Not covered by automated tests

- Docker images and Compose are checked by the CI `docker` job (build) but were not built in the development workspace (no access to Docker Hub there). See `docs/learning/phase-9.md`.
- Real SMTP delivery (the console backend is used in tests).
- Load behaviour: see `docs/load-testing.md`.
