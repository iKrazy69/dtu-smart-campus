# DTU Smart Campus – Resource Booking & Management Platform

A multi-role web platform for booking shared university resources (classrooms, seminar halls, labs, sports facilities, equipment) without double bookings.

> Independent student project. It is not affiliated with, used by, or endorsed by Delhi Technological University.

## Status

| Phase | State |
|---|---|
| 0 – Project setup | Done |
| 1 – Backend foundations (config, DB session, errors, health checks) | Done |
| 2 – Database schema and migrations | Done |
| 3 – Authentication, roles, user management | Done |
| 4 – Resources, categories, schedules, blocks, policies | Done |
| 5 – Availability and booking engine | Done |
| 7 – Waitlist, QR check-in, notifications, analytics, audit log | Done (built before 6) |
| 6 – React frontend (all pages, three roles) | Done |
| 8 – Security hardening and full test pass | Done |
| 9 – Docker, Docker Compose, GitHub Actions | Written; images not yet built (see Phase 9 notes) |
| 10 – Public deployment | Prepared, not executed (needs your cloud account; see [deployment guide](docs/deployment.md)) |
| 11 – Load test, final docs | Next |

The web app runs at `http://localhost:5173` and the API docs at `http://localhost:8000/docs` (see [Phase 6 notes](docs/learning/phase-6.md) for the three commands).

## What already works

- Multi-tenant schema: every table carries `tenant_id`, and composite foreign keys stop rows from pointing across universities.
- Double booking blocked **by PostgreSQL itself** (exclusion constraint on resource + time range with `btree_gist`), tested with 20 simultaneous inserts.
- Register / login / refresh / logout with short-lived JWT access tokens and rotating refresh tokens in `httpOnly` cookies, reuse detection, CSRF double-submit, Argon2 password hashing and Redis rate limiting.
- Role-based access control (student, manager, admin) backed by `roles` / `permissions` tables, with tenant-scoped admin user management.
- Audit log, request ids, security headers, one consistent error format, liveness and readiness checks.

## Planned stack

| Layer | Technology |
|---|---|
| Frontend | React, Vite, Tailwind CSS, React Router, Axios |
| Backend | Python, FastAPI, Pydantic, SQLAlchemy, Alembic, JWT |
| Data | PostgreSQL, Redis |
| Background jobs | Celery (Redis broker) |
| Testing | Pytest, HTTPX, React Testing Library, k6 |
| DevOps | Docker, Docker Compose, GitHub Actions |

## Run the backend locally

On macOS with Homebrew, `bash scripts/setup-mac.sh` does the whole setup and runs the tests. Manually: start PostgreSQL and Redis and create a `smartcampus` database user (see [Phase 1 notes](docs/learning/phase-1.md#1-start-the-services-on-your-mac-one-time)), then from `backend/`:

```
cp .env.example .env
```

```
uv sync
```

```
uv run alembic upgrade head
```

```
uv run python -m app.seed
```

```
uv run uvicorn app.main:app --reload
```

Tests (use a separate `smartcampus_test` database):

```
uv run pytest
```

## Docs

- [Project overview and architecture](docs/00-overview.md)
- [Database design and ER diagram](docs/database.md)
- [Security](docs/security.md) · [Testing](docs/testing.md)
- Learning notes: [Phase 1](docs/learning/phase-1.md) · [Phase 2](docs/learning/phase-2.md) · [Phase 3](docs/learning/phase-3.md) · [Phase 4](docs/learning/phase-4.md) · [Phase 5](docs/learning/phase-5.md) · [Phase 6](docs/learning/phase-6.md) · [Phase 7](docs/learning/phase-7.md) · [Phase 8](docs/learning/phase-8.md) · [Phase 9](docs/learning/phase-9.md) · [Phase 10](docs/learning/phase-10.md)
