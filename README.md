# DTU Smart Campus – Resource Booking & Management Platform

A multi-role web platform for booking shared university resources (classrooms, seminar halls, labs, sports facilities, equipment), built so that **two people can never book the same resource for overlapping times**, even when they click at the same instant.

> Independent student project. It is not affiliated with, used by, or endorsed by Delhi Technological University. All data shown is made-up demo data.

![Availability calendar and booking form](docs/screenshots/resource-availability.png)

## The problem

Universities often manage rooms, halls, labs and equipment with forms, spreadsheets and messages. That leads to double bookings, unused rooms that look "taken", no-shows nobody tracks, heavy admin work and no usage data. This platform puts it all in one place, for students, the managers who look after resources, and university administrators, and it can host several universities in one installation.

## Features

**Students:** search and filter resources, see a live availability grid, book (or request approval), cancel within the rules, join a waitlist for a taken slot and accept an offer when it frees up, check in with a QR code, get notifications.

**Resource managers:** only their own resources: weekly opening hours, maintenance and other blocks (with a safe way to cancel clashing bookings), approve or reject requests, QR and manual check-in, analytics.

**Administrators:** users and roles, resources and categories, manager assignment, university-wide booking rules, all bookings, CSV export, analytics, audit log.

**Under the hood**
- Double booking blocked **by PostgreSQL itself** (exclusion constraint on resource + time range), with a row lock in the booking service; proven by concurrency tests at the database, service and HTTP level, and by a 50-way race in a load test.
- Multi-tenant: `tenant_id` everywhere, every query scoped, composite foreign keys so rows can never point across universities.
- Secure auth: 15-minute JWTs kept in memory, rotating refresh tokens in httpOnly cookies with theft detection, CSRF protection, Argon2 hashing, Redis rate limiting, role-based permissions plus per-object scope checks.
- Waitlist with expiring offers (a second exclusion constraint makes double offers impossible), QR check-in, automatic no-shows, reminders.
- Notifications use an outbox: rows written with the change, emails sent by Celery after commit, retried if Redis was down.
- Analytics from real rows: utilisation, peak hours, cancellation and no-show rates, daily and weekly trends.

## Screenshots

| | |
|---|---|
| ![Resources](docs/screenshots/resources.png) Finding a resource | ![QR](docs/screenshots/qr-code.png) Check-in QR code |
| ![Approvals](docs/screenshots/approvals.png) Manager approvals | ![Manage resource](docs/screenshots/manage-resource.png) Weekly hours and blocks |
| ![Analytics](docs/screenshots/analytics.png) Admin analytics (demo data) | ![Users](docs/screenshots/users.png) User management |

More: [landing page](docs/screenshots/landing.png), [my bookings](docs/screenshots/my-bookings.png), [check-in](docs/screenshots/checkin.png), [phone layout](docs/screenshots/mobile-resources.png).

## Tech stack

| Layer | Technology |
|---|---|
| Frontend | React 19, Vite, Tailwind CSS 4, React Router, Axios |
| Backend | Python 3.12, FastAPI, Pydantic, SQLAlchemy 2, Alembic, PyJWT, Argon2 |
| Data | PostgreSQL 17 (`btree_gist`, range types, exclusion constraints), Redis 7 |
| Background jobs | Celery with Redis as broker, beat scheduler |
| Testing | Pytest, HTTPX test client, Vitest, React Testing Library, k6 |
| DevOps | Docker, Docker Compose, nginx, Caddy, GitHub Actions |

## Architecture

```mermaid
flowchart LR
    B[React app] -- HTTPS --> C[Caddy] --> N[nginx]
    N -- /api --> A[FastAPI]
    A --> P[(PostgreSQL)]
    A --> R[(Redis)]
    R --> W[Celery worker + beat]
    W --> P
```

Details: [architecture](docs/architecture.md) · [database design and ER diagram](docs/database.md) · [API overview](docs/api.md) (full interactive docs at `/docs`).

## Run it

**Option A: Docker** (needs Docker, e.g. colima on macOS):

```
cp .env.example .env
```

```
docker compose up --build
```

Then, once, add demo data:

```
docker compose run --rm backend python -m app.seed
```

Open http://localhost:8080.

**Option B: on a Mac without Docker** (Homebrew; installs PostgreSQL, Redis and Node, sets everything up and runs both test suites):

```
bash scripts/setup-mac.sh
```

Then run the API, the worker and the frontend as described in [Phase 6 notes](docs/learning/phase-6.md) and open http://localhost:5173.

**Demo accounts** (university "DTU (demo data)"): `student@dtu.example` / `DemoStudent#2026`, `manager@dtu.example` / `DemoManager#2026`, `admin@dtu.example` / `DemoAdmin#2026`. A second demo university (`sample-uni`, emails `@sample.example`) shows that tenants are isolated.

Configuration is through environment variables: see [`.env.example`](.env.example) (Docker) and [`backend/.env.example`](backend/.env.example) (local).

## Tests

- **Backend:** 183 tests against a real PostgreSQL database and Redis (`cd backend` then `uv run pytest`): booking rules, concurrency, auth and token attacks, role and tenant sweeps, waitlist, check-in, jobs, analytics. Line coverage of `app/` measured at 92 %.
- **Frontend:** 33 tests with Vitest and React Testing Library (`cd frontend` then `npm test`).
- **Load:** k6 scripts in `loadtest/`. On a 2-vCPU cloud machine running everything (API, database, worker and k6): 50 browsing users with 0 errors and p95 144 ms; five 50-way races for one slot each produced exactly one booking and no server errors. Full numbers and setup in [load testing](docs/load-testing.md).

How the tests are organised and what they found: [testing](docs/testing.md). Every security control mapped to its code and test: [security](docs/security.md).

## Deployment

Prepared for a single VM with Docker Compose, Caddy (automatic HTTPS), nightly backups and an admin CLI: [deployment guide](docs/deployment.md). **Not deployed yet**; this section will get the live URL once it is.

## Known limitations

- Single-VM deployment: no high availability or automatic scaling; backups stay on the same machine.
- No email verification, password reset by email, or multi-factor authentication yet.
- The rate limiter allows requests if Redis is down (a deliberate choice, logged).
- Load numbers come from one shared 2-vCPU machine, not a production environment.
- Docker images are built by CI; they were not built on the development machine.

## Future improvements

- Recurring bookings (every Tuesday for a semester) and calendar export (iCal).
- Email verification, password reset, MFA for administrators.
- Managed PostgreSQL with point-in-time recovery, two or more API instances, off-site backups, a staging environment.
- TypeScript in the frontend; end-to-end tests in CI with Playwright.
- Per-tenant branding and a super-admin console for onboarding universities.

## Project status

| Phase | State |
|---|---|
| 0 – Setup | Done |
| 1 – Backend foundations | Done |
| 2 – Database schema and migrations | Done |
| 3 – Authentication, roles, users | Done |
| 4 – Resources, categories, schedules, blocks, policies | Done |
| 5 – Availability and booking engine | Done |
| 6 – React frontend | Done |
| 7 – Waitlist, QR check-in, notifications, analytics, audit log | Done |
| 8 – Security hardening and full test pass | Done |
| 9 – Docker, Compose, GitHub Actions | Done (first image build happens in CI) |
| 10 – Public deployment | Prepared, not executed |
| 11 – Load testing and documentation | Done |

Learning notes for each phase (concepts, interview questions): [1](docs/learning/phase-1.md) · [2](docs/learning/phase-2.md) · [3](docs/learning/phase-3.md) · [4](docs/learning/phase-4.md) · [5](docs/learning/phase-5.md) · [6](docs/learning/phase-6.md) · [7](docs/learning/phase-7.md) · [8](docs/learning/phase-8.md) · [9](docs/learning/phase-9.md) · [10](docs/learning/phase-10.md) · [11](docs/learning/phase-11.md)

## About this app

### What it does

Smart Campus lets students see when a classroom, seminar hall, lab, sports facility or piece of equipment is free and book it in a few clicks. Managers set opening hours, block time for maintenance and approve requests. Administrators manage users, resources and booking rules, and see how every space is used.

### What it is for

Universities often handle shared spaces through forms, spreadsheets and messages. That leads to double bookings, rooms held by people who never turn up, and nobody knowing what is actually free. This app replaces all of that with one place that keeps a reliable record of every booking.

### Why use it

- Two people can never hold the same slot.
- Availability is always live, never an old copy.
- Waitlists and automatic no-show release put idle rooms back to use.
- Less admin work: approvals, reminders and reports are built in.
- Each university's data is kept separate.

## Author

**Moksh Kumar**

- Email: [mokshwastaken05@gmail.com](mailto:mokshwastaken05@gmail.com)
- GitHub: [github.com/iKrazy69](https://github.com/iKrazy69)
