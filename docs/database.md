# Database design

PostgreSQL 17 locally (the tests also pass on PostgreSQL 16). The schema is created by one Alembic migration: `backend/alembic/versions/0001_initial_schema.py`. The SQLAlchemy models in `backend/app/models/` describe the same schema, and `alembic check` confirms the two agree.

## Rules that apply to every table

| Rule | Why |
|---|---|
| `id` is a UUID on main tables | Cannot be guessed, does not reveal how many rows exist |
| Roles and permissions use small integers | Tiny fixed lists, seeded by the migration |
| Every time is `timestamptz`, stored in UTC | One clear moment in time; each tenant has a `timezone` for display |
| Status columns are `VARCHAR` + `CHECK (status IN (...))` | Easier to change later than PostgreSQL enum types |
| Tenant-owned tables have `tenant_id` | One shared database for many universities (multi-tenancy) |
| Composite foreign keys like `(tenant_id, resource_id)` | The database refuses a row that points at another university's data |
| Every constraint has a predictable name (`uq_`, `ck_`, `fk_`, `ix_`, `ex_`) | Later migrations can find and change them |

## ER diagram

```mermaid
erDiagram
    tenants ||--|| booking_policies : "has one"
    tenants ||--o{ users : has
    tenants ||--o{ resource_categories : has
    tenants ||--o{ resources : has
    tenants ||--o{ audit_logs : has
    roles ||--o{ users : "given to"
    roles }o--o{ permissions : "role_permissions"
    users ||--o{ refresh_tokens : owns
    resource_categories ||--o{ resources : groups
    resources ||--o{ resource_managers : "managed by"
    users ||--o{ resource_managers : manages
    resources ||--o{ availability_schedules : "weekly hours"
    resources ||--o{ blocked_slots : "blocked by"
    resources ||--o{ bookings : "booked in"
    users ||--o{ bookings : makes
    bookings ||--o| checkins : "checked in by"
    resources ||--o{ waitlist_entries : "queued for"
    users ||--o{ waitlist_entries : joins
    bookings |o--o{ waitlist_entries : "created from offer"
    users ||--o{ notifications : receives
    bookings |o--o{ notifications : about
    users |o--o{ audit_logs : "actor of"

    tenants {
        uuid id PK
        varchar slug UK
        varchar name
        varchar timezone
        varchar allowed_email_domain
        bool is_active
    }
    booking_policies {
        uuid tenant_id PK,FK
        int max_duration_minutes
        int min_duration_minutes
        int advance_booking_days
        int cancellation_deadline_hours
        int buffer_minutes
        int slot_minutes
        int max_active_bookings_per_user
        int waitlist_offer_minutes
        int checkin_grace_minutes
    }
    users {
        uuid id PK
        uuid tenant_id FK
        smallint role_id FK
        varchar email "unique per tenant, lowercase"
        varchar password_hash "argon2"
        bool is_active
    }
    roles {
        smallint id PK
        varchar name UK
    }
    permissions {
        smallint id PK
        varchar code UK
    }
    refresh_tokens {
        uuid id PK
        uuid user_id FK
        uuid family_id
        varchar token_hash UK "sha256"
        timestamptz expires_at
        timestamptz revoked_at
        uuid replaced_by_id FK
    }
    resource_categories {
        uuid id PK
        uuid tenant_id FK
        varchar name "unique per tenant"
    }
    resources {
        uuid id PK
        uuid tenant_id FK
        uuid category_id FK
        varchar name "unique per tenant"
        int capacity
        varchar status
        bool requires_approval
        time opening_time
        time closing_time
    }
    resource_managers {
        uuid resource_id PK,FK
        uuid user_id PK,FK
        uuid tenant_id FK
    }
    availability_schedules {
        uuid resource_id PK,FK
        smallint weekday PK "0 = Monday"
        time open_time
        time close_time
        bool is_closed
    }
    blocked_slots {
        uuid id PK
        uuid resource_id FK
        timestamptz start_at
        timestamptz end_at
        varchar kind
    }
    bookings {
        uuid id PK
        uuid tenant_id FK
        uuid resource_id FK
        uuid user_id FK
        timestamptz start_at
        timestamptz end_at
        timestamptz buffer_end_at
        tstzrange period "generated"
        varchar status
        varchar checkin_token UK
    }
    waitlist_entries {
        uuid id PK
        uuid resource_id FK
        uuid user_id FK
        timestamptz start_at
        timestamptz end_at
        varchar status
        timestamptz offer_expires_at
        uuid booking_id FK
    }
    checkins {
        uuid id PK
        uuid booking_id FK,UK
        uuid verified_by FK
        varchar method
    }
    notifications {
        uuid id PK
        uuid user_id FK
        varchar type
        timestamptz read_at
        varchar email_status
    }
    audit_logs {
        bigint id PK
        uuid tenant_id FK
        uuid actor_user_id FK
        varchar action
        jsonb details
        inet ip_address
    }
```

## Tables one by one

**tenants** – one row per university. `slug` (e.g. `dtu`) is what users pick on the login page. `allowed_email_domain`, if set, limits self-registration to that email domain.

**booking_policies** – one row per tenant (primary key = `tenant_id`). Default rules: max 240 min, min 30 min, book up to 30 days ahead, cancel up to 2 h before, no buffer, 30-min slots, at most 5 active bookings per user, waitlist offers last 30 min, check-in opens 15 min before the start, a booking with no check-in 15 min after the start becomes a no-show, reminder 60 min before. `CHECK` constraints stop impossible values (for example max < min).

**roles / permissions / role_permissions** – the access-control lists. Three roles (student 1, manager 2, admin 3), twelve permissions, and a link table (many-to-many). Seeded by the migration. A test checks that the seed matches `app/core/permissions.py`.

**users** – belongs to one tenant, has one role. `UNIQUE (tenant_id, email)` means the same email can exist in two universities but only once in each. `CHECK (email = lower(email))` keeps emails lowercase so the unique rule cannot be dodged with capital letters. Passwords are stored only as Argon2 hashes.

**refresh_tokens** – one row per refresh token, storing only its SHA-256 hash. `family_id` groups every token that came from one login; `replaced_by_id` links a used token to the one that replaced it. This is what makes theft detection possible (see `docs/learning/phase-3.md`).

**resource_categories** – Classroom, Seminar hall, Lab and so on, per tenant.

**resources** – anything bookable. Holds capacity, location, facilities (a text array), status (`active`, `maintenance`, `inactive`), whether bookings need approval, default opening hours, and optional overrides of the tenant policy (`NULL` = use the tenant policy).

**resource_managers** – which managers look after which resources (many-to-many). Primary key `(resource_id, user_id)`.

**availability_schedules** – optional per-weekday hours that override a resource's default hours (`weekday` 0 = Monday, like Python). Times are in the tenant's local time.

**blocked_slots** – maintenance or manual blocks. `CHECK (end_at > start_at)`.

**bookings** – the core table.
- `buffer_end_at` = `end_at` + the buffer that applied when the booking was made.
- `period` is a **generated column**: PostgreSQL fills it with `tstzrange(start_at, buffer_end_at, '[)')`. `[)` means "includes the start, excludes the end", so a booking ending at 11:00 and another starting at 11:00 do not overlap.
- `ex_bookings_no_overlap` is an **exclusion constraint**: `EXCLUDE USING gist (resource_id WITH =, period WITH &&) WHERE (status IN ('pending','confirmed','completed','no_show'))`. In words: no two slot-holding bookings may have the same resource AND overlapping periods. Cancelled and rejected bookings free the slot.
- `checkin_token` is unique and set only for confirmed bookings (Phase 7).

**waitlist_entries** – people waiting for a slot. Queue order is `created_at, id` (not stored). A partial unique index stops one user queueing twice for the same open slot. A second exclusion constraint, `ex_waitlist_entries_one_offer`, makes sure two people are never offered overlapping times on one resource.

**checkins** – one row when someone checks in. `UNIQUE (booking_id)` makes a second check-in impossible at the database level.

**notifications** – in-app messages. `email_status` (`pending`, `sent`, `failed`, `skipped`) also makes each row an **outbox** entry: if Redis is down when a booking is made, the email is still recorded as `pending` and a periodic job retries it.

**audit_logs** – who did what, when, from which IP. `details` is JSONB for flexible extra data. Written in the same transaction as the change.

## Normalisation

The schema is in third normal form (3NF): each fact lives in one place. Role names live in `roles`, not repeated on users; category names in `resource_categories`, not on each resource. Two deliberate exceptions:
- `tenant_id` is repeated on child tables (e.g. `bookings`). This is redundancy on purpose: it makes every tenant filter a simple `WHERE tenant_id = ...` and lets composite foreign keys enforce isolation.
- `bookings.buffer_end_at` stores the buffer that applied at booking time, so changing the policy later does not silently change existing bookings.

## Why the double-booking rule lives in the database

"Check for overlap, then insert" has a gap between the check and the insert. Two requests can both check, both see nothing, and both insert (a race condition). The exclusion constraint closes that gap: PostgreSQL checks and inserts as one atomic step, and when two transactions collide, one waits for the other and then fails with error `23P01` (`exclusion_violation`). The test `test_simultaneous_conflicting_inserts_only_one_wins` starts 20 threads that insert the same slot at the same moment and checks that exactly one succeeds.

A real observation from that test: when many raw inserts race with no other locking, PostgreSQL sometimes resolves two waiting inserts by aborting one with a **deadlock** error (`40P01`) instead of `23P01`. Correctness is unchanged (still exactly one row), but deadlock detection waits about a second first. That is why the booking service also takes a row lock on the resource (`SELECT ... FOR UPDATE`) before inserting: requests for the same resource queue up one by one, and the constraint stays as the final safety net.

## Indexes

Besides the indexes created by primary keys, unique constraints and the GiST exclusion constraints:

| Index | Used for |
|---|---|
| `ix_bookings_user_start (user_id, start_at)` | "My bookings", upcoming first |
| `ix_bookings_resource_start (resource_id, start_at)` | Availability calendar of one resource |
| `ix_bookings_tenant_status_start (tenant_id, status, start_at)` | Admin lists, approvals queue, analytics |
| `ix_waitlist_entries_resource_status_created` | Finding the next person in the queue |
| `ix_notifications_user_created (user_id, created_at)` | Notification list |
| `ix_notifications_email_pending` (partial, `WHERE email_status = 'pending'`) | Email retry job |
| `ix_audit_logs_tenant_created`, `ix_audit_logs_entity` | Audit log pages and "history of this object" |
| `ix_refresh_tokens_family_id`, `ix_refresh_tokens_user_id` | Revoking a family or all of a user's sessions |
