# 00 – What we are building and how it fits together

## 1. The problem in one paragraph

A university has shared things people want to use at a certain time: rooms, halls, labs, courts, equipment. Today that is handled with forms, spreadsheets and messages, which leads to double bookings, no-shows, and nobody knowing what is free. We are building one website where students book, managers look after their resources, and admins run the whole thing, and where **two people can never hold the same resource for overlapping times**.

## 2. The three roles

| Role | In short |
|---|---|
| Student | Finds a resource, checks free slots, books, cancels, joins a waitlist, checks in with a QR code |
| Resource manager | Looks after only the resources assigned to them: schedules, blocks, approvals, check-ins |
| Admin | Runs one university: users, resources, policies, reports, analytics, audit log |

Every rule about who can do what is enforced **on the server**. Hiding a button in the browser is only cosmetic.

## 3. The architecture

```mermaid
flowchart LR
    B[Browser<br/>React app] -- HTTPS + JSON --> API[FastAPI backend]
    API -- SQL via SQLAlchemy --> PG[(PostgreSQL)]
    API -- cache / queue a job --> R[(Redis)]
    R -- job --> W[Celery worker]
    W -- read/write --> PG
    W -- send --> E[Email service]
```

What each box does:

- **React app (frontend)** – the pages the user sees. It runs in the user's browser. It never talks to the database directly; it only calls the API.
- **FastAPI (backend)** – the brain. Receives HTTP requests, checks who you are (authentication) and what you may do (authorisation), applies business rules, talks to the database, returns JSON.
- **PostgreSQL** – the permanent record: users, resources, bookings, waitlists, audit logs. It is also our last line of defence against double booking, because it can refuse an overlapping row itself.
- **Redis** – a very fast in-memory store. We use it as the queue that hands jobs to Celery, and later for caching and rate limiting.
- **Celery worker** – a separate Python process that does slow work in the background (sending emails, marking no-shows, expiring waitlist offers) so the API can reply instantly.

## 4. One request, end to end

Example: a student books Seminar Hall 2 from 10:00 to 11:00.

1. React sends `POST /api/v1/bookings` with the resource, times and purpose, plus the access token in the `Authorization` header.
2. FastAPI **validates** the body with Pydantic (are the times real? is end after start?).
3. FastAPI **authenticates** (is the token valid?) and **authorises** (is this a student of this university? is the resource in the same university?).
4. The **service layer** applies policy (max duration, advance limit, buffer time, approval needed?).
5. The **database** inserts the booking inside a transaction. If another booking overlaps, PostgreSQL rejects it with a constraint error, even if both requests arrived at the same millisecond.
6. FastAPI returns `201 Created` (or `409 Conflict`), and **queues** a "send confirmation email" job in Redis.
7. The Celery worker picks up the job and sends the email. The student did not wait for it.

## 5. Why the database must stop double booking

If the check is only "look for an overlap, then insert", two requests can both look, both see nothing, and both insert. That gap between the check and the insert is a **race condition**. The frontend cannot fix it, and plain Python code cannot fully fix it either when several server processes run at once. PostgreSQL can: an **exclusion constraint** on a time range says "no two rows for the same resource may have overlapping ranges", and the database enforces it atomically. We will build it in Phase 5 and write a test that fires simultaneous requests at it.

## 6. Multi-university (multi-tenant) from day one

Every main table gets a `tenant_id` (the university). Every query is filtered by the logged-in user's tenant. It is cheap to add now and painful to add later. One shared database, one set of tables, strict filtering. Nothing fancier until it is needed.

## 7. Planned folder layout

```
dtu-smart-campus/
├── backend/        FastAPI app, models, schemas, services, tests   (Phase 1+)
├── frontend/       React + Vite app                                  (Phase 6)
├── docs/           These notes, ER diagram, API notes, test results
├── .gitignore
└── README.md
```

Folders appear only when the phase that needs them starts.

## 8. Roadmap

| Phase | Goal |
|---|---|
| 0 | Understand the architecture, install tools, create the repo |
| 1 | HTTP and API basics, first FastAPI app, first PostgreSQL connection |
| 2 | Database design, ER diagram, SQLAlchemy models, Alembic migrations |
| 3 | Registration, login, JWT access + refresh tokens, roles |
| 4 | Resources and categories |
| 5 | Availability and the booking engine (double-booking protection) |
| 6 | React frontend |
| 7 | Waitlist, QR check-in, notifications, analytics |
| 8 | Security hardening and full test suite |
| 9 | Docker, Docker Compose, GitHub Actions |
| 10 | Public deployment |
| 11 | Load testing with k6, documentation, README polish |

## 9. Tools needed and what was found on this Mac (10 Dec 2026)

| Tool | Why we need it | Status |
|---|---|---|
| git | Version control | Installed (2.54.0) |
| Homebrew | Installs everything else on macOS | Installed |
| Python 3.11+ | Backend language | 3.11.15 via Homebrew (system 3.9.6 is too old, do not use it) |
| uv | Creates virtual environments and installs Python packages, fast | Installed (0.11.14) |
| Node.js + npm | Runs the React/Vite tooling | **Missing** – needed in Phase 6 |
| PostgreSQL | Database | **Missing** – needed in Phase 1 |
| Redis | Queue and cache | **Missing** – needed in Phase 7 |
| GitHub CLI (`gh`) | Create the GitHub repo from the terminal | **Missing** – optional |
| Docker Desktop | Containers | **Missing** – needed in Phase 9 |
| k6 | Load testing | **Missing** – needed in Phase 11 |

We install each tool when its phase starts, not all at once.
