# Architecture

## Components

```mermaid
flowchart LR
    subgraph Browser
        SPA[React app<br/>Vite build]
    end
    subgraph Server["Docker Compose"]
        CADDY[Caddy<br/>HTTPS] --> NGINX[nginx<br/>static files + /api proxy]
        NGINX --> API[FastAPI<br/>uvicorn x2]
        API --> PG[(PostgreSQL 17)]
        API --> REDIS[(Redis 7)]
        WORKER[Celery worker<br/>+ beat] --> REDIS
        WORKER --> PG
        MIGRATE[migrate job<br/>alembic upgrade head] --> PG
    end
    SPA -- HTTPS, same origin --> CADDY
    WORKER -- SMTP --> MAIL[Email provider]
```

| Component | Responsibility |
|---|---|
| React app | Pages for the three roles; keeps the access token in memory; follows the permission flags the API returns |
| nginx | Serves the built app, falls back to `index.html`, forwards `/api` and `/docs`, sets the app's CSP and security headers |
| FastAPI | Validation (Pydantic), authentication (JWT), authorisation (permissions + scope), business rules in services, one error format |
| PostgreSQL | All persistent data, and the final guarantees: exclusion constraints against double booking and overlapping waitlist offers, composite tenant foreign keys, unique check-ins |
| Redis | Celery queue (db 1), rate-limit counters and the analytics cache (db 0) |
| Celery worker + beat | Emails from the notification outbox; reminders, no-shows, completions, stale requests, waitlist expiry, email retries |
| Caddy (production) | HTTPS certificates and HSTS |

## Backend layers

```
app/api/routes/   HTTP only: parse input, pick the dependencies, shape the output
app/api/deps.py   database session, current user, permission checks
app/services/     business rules and transactions (bookings, waitlist, resources, ...)
app/models/       SQLAlchemy tables and constraints
app/schemas/      Pydantic request and response models
app/tasks/        Celery app, email task, periodic jobs
app/core/         settings, security, errors, middleware, rate limits, Redis
```

Routes never touch the database directly except through services (the audit log list is the one small exception). Services never know about HTTP. That keeps the rules testable on their own and reusable from Celery jobs and the CLI.

## A booking, end to end

```mermaid
sequenceDiagram
    actor S as Student
    participant UI as React
    participant API as FastAPI
    participant DB as PostgreSQL
    participant Q as Redis queue
    participant W as Celery worker
    S->>UI: picks slots, clicks Book
    UI->>API: POST /api/v1/bookings (Bearer token)
    API->>API: validate body, check token + permission, rate limit
    API->>DB: BEGIN; SELECT resource FOR UPDATE
    API->>DB: check hours, limits, blocks, waitlist holds, overlaps
    API->>DB: INSERT booking (+ notification, audit log)
    DB-->>API: OK (or 23P01 exclusion violation -> 409)
    API->>DB: COMMIT
    API->>Q: queue "send email for notification N" (after commit)
    API-->>UI: 201 booking with can_cancel / has_qr flags
    Q->>W: task
    W->>DB: load notification, send email, mark sent
```

## Key decisions

| Decision | Why | Trade-off |
|---|---|---|
| Double booking stopped by a PostgreSQL exclusion constraint, plus a row lock in the service | Correct even with many API processes and simultaneous requests | PostgreSQL-specific (`btree_gist`, range types) |
| Shared database, `tenant_id` on every table, composite foreign keys | Simple to run; isolation enforced by queries and by the database | One noisy tenant affects others; no per-tenant backups |
| Synchronous SQLAlchemy in FastAPI's thread pool | Simpler to learn and debug; Celery reuses the same code | Fewer concurrent requests per process than async; mitigated by multiple workers |
| JWT access token in memory + rotating refresh token in an httpOnly cookie | No long-lived token readable by scripts; theft of a refresh token is detected | Needs CSRF protection on two endpoints and a same-origin setup |
| Notifications as an outbox, emails queued after commit | No emails for rolled-back changes; API never waits for email; nothing lost if Redis blips | Emails can be delayed until the retry job runs |
| Permissions in tables + scope checks in services | Roles are data; "which objects" is explicit code | Two places to look when debugging access |
| VARCHAR + CHECK instead of enum types | Easy to change in migrations | Values are not a separate type in the database |
| No chart, state or UI libraries in the frontend | Fewer dependencies to learn and update | More hand-written components |
| One VM with Compose for deployment | Same stack as local, cheap, easy to explain | No high availability |

See also: [database design](database.md), [security](security.md), [testing](testing.md), [load testing](load-testing.md), [deployment](deployment.md).
