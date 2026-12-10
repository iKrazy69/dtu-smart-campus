# Phase 2 – Database design and migrations

Goal: design every table before writing business logic, put the most important rules (no double booking, no cross-tenant links, one check-in per booking) into the database itself, and create the schema with a migration.

Full table-by-table reference and the ER diagram: [`docs/database.md`](../database.md).

## 1. What was built

| File | Job |
|---|---|
| `app/models/tenant.py` | `tenants`, `booking_policies` |
| `app/models/user.py` | `roles`, `permissions`, `role_permissions`, `users`, `refresh_tokens` |
| `app/models/resource.py` | `resource_categories`, `resources`, `resource_managers`, `availability_schedules`, `blocked_slots` |
| `app/models/booking.py` | `bookings`, `waitlist_entries`, `checkins` |
| `app/models/notification.py` | `notifications` |
| `app/models/audit.py` | `audit_logs` |
| `alembic.ini`, `alembic/env.py` | Alembic setup; the database URL comes from the app settings |
| `alembic/versions/0001_initial_schema.py` | Creates everything, installs `btree_gist`, seeds roles and permissions |
| `tests/test_database_constraints.py` | Proves the database rules with plain SQL inserts |

## 2. Commands

From the backend folder.

Apply all migrations:

```
uv run alembic upgrade head
```

See which migration the database is on:

```
uv run alembic current
```

Undo everything (careful: deletes all data):

```
uv run alembic downgrade base
```

Check that the models and the migrations agree:

```
uv run alembic check
```

Expected: `No new upgrade operations detected.`

Look at the bookings table in psql:

```
psql -U smartcampus -d smartcampus -c "\d bookings"
```

You will see the line `"ex_bookings_no_overlap" EXCLUDE USING gist (resource_id WITH =, period WITH &&) WHERE (...)`.

Later, when a model changes, create a new migration and always read it before applying:

```
uv run alembic revision --autogenerate -m "describe the change"
```

## 3. The double-booking guarantee

```sql
period tstzrange GENERATED ALWAYS AS (tstzrange(start_at, buffer_end_at, '[)')) STORED

EXCLUDE USING gist (resource_id WITH =, period WITH &&)
  WHERE (status IN ('pending', 'confirmed', 'completed', 'no_show'))
```

- `tstzrange(a, b, '[)')` is a time range that includes `a` and excludes `b`, so 10:00–11:00 and 11:00–12:00 do not overlap.
- `&&` means "overlaps".
- The constraint says: no two rows may have the same `resource_id` AND overlapping `period`, counting only bookings that hold the slot.
- `btree_gist` is a standard PostgreSQL extension that lets one GiST index handle the plain `=` on `resource_id` together with the range `&&`.
- The buffer is stored in `buffer_end_at`, so cleaning time after a booking blocks the next one too.

When two transactions try to insert overlapping bookings at the same time, PostgreSQL makes the second one wait for the first. If the first commits, the second fails with SQLSTATE `23P01`. The booking service (Phase 5) will turn that into a `409 Conflict`.

Under heavy racing with no other lock, PostgreSQL may instead abort one of two waiting inserts as a deadlock (`40P01`). Still only one booking is saved. The booking service (Phase 5) avoids this by locking the resource row first, so requests for one resource queue up.

## 4. Tenant isolation inside the database

`bookings` has `FOREIGN KEY (tenant_id, resource_id) REFERENCES resources (tenant_id, id)`. A plain `resource_id` foreign key would only check that the resource exists. The composite key also checks it belongs to the same tenant as the booking. The same pattern is used for users, categories, managers, waitlist, check-ins and notifications. Even a bug in Python code cannot create a booking that mixes two universities.

## 5. What the tests prove

| Test | Proves |
|---|---|
| `test_overlapping_bookings_are_rejected` | Overlap -> error 23P01 |
| `test_back_to_back_bookings_are_allowed` | `[)` ranges: touching is fine |
| `test_cancelled_or_rejected_bookings_free_the_slot` | Partial constraint (`WHERE status IN ...`) |
| `test_buffer_time_keeps_a_gap_after_a_booking` | Buffer works |
| `test_booking_cannot_mix_tenants` | Composite foreign key, error 23503 |
| `test_simultaneous_conflicting_inserts_only_one_wins` | 20 threads, same slot, same instant: exactly 1 row saved |
| `test_a_booking_can_be_checked_in_only_once` | `UNIQUE (booking_id)` on check-ins |
| `test_two_waitlist_offers_cannot_overlap` | Waitlist exclusion constraint |
| `test_roles_and_permissions_seed_matches_code` | Migration seed = `app/core/permissions.py` |

The test setup runs `upgrade head`, `downgrade base`, `upgrade head` on every run, so a broken downgrade is caught too.

## 6. Common errors

| Symptom | Fix |
|---|---|
| `data type uuid has no default operator class for access method "gist"` | `btree_gist` is missing. The migration installs it; make sure the database owner is `smartcampus`. |
| `Can't locate revision identified by ...` | The database's `alembic_version` points at a migration file that no longer exists. Never delete applied migration files. |
| Autogenerate creates an empty or wrong migration | `app/models/__init__.py` must import every model, and you must be in the backend folder. Always read a generated migration before running it. |

## 7. Key concepts

- **Primary key / foreign key / unique / check constraint**: rules the database enforces on every write, no matter which code wrote it.
- **Exclusion constraint**: a generalised unique constraint: "no two rows where these operators all return true".
- **Range types** (`tstzrange`): a start and end stored as one value, with operators such as overlap (`&&`).
- **Generated column**: a column PostgreSQL computes from other columns.
- **Partial index / partial constraint**: applies only to rows matching a `WHERE`.
- **Migration**: a versioned, reviewable script that changes the schema, applied the same way on every machine.
- **Normalisation (3NF)**: each fact stored once; deliberate exceptions are documented.

## 8. Interview questions

**1. How do you stop two users booking the same room at the same time?**
With a PostgreSQL exclusion constraint on `(resource_id, time range)` using `btree_gist`. A check in application code ("look, then insert") has a race window between the look and the insert. The constraint is checked atomically by the database, so even two requests in the same millisecond on different servers cannot both succeed. I have a test that fires 20 simultaneous inserts and asserts exactly one row is stored.

**2. Why `'[)'` ranges?**
Half-open ranges include the start and exclude the end. A booking ending at 11:00 and the next starting at 11:00 then do not overlap, which matches how people think about back-to-back bookings. Closed ranges would reject them.

**3. Why store all times as `timestamptz` in UTC?**
A `timestamptz` is an exact moment, independent of where the server runs. Converting to the university's local time only for display avoids daylight-saving and server-timezone bugs, and lets one database serve universities in different time zones.

**4. How does the database enforce tenant isolation?**
Every tenant-owned table has `tenant_id`, and links between tables use composite foreign keys that include `tenant_id`. A booking in university B cannot reference a resource in university A because the pair `(B, resource)` does not exist in `resources`. The application also filters every query by tenant; the database is the safety net.

**5. Why `VARCHAR` with `CHECK` instead of PostgreSQL enum types, and why UUIDs?**
Adding or renaming a value in a PostgreSQL enum needs special migration steps; a `CHECK` constraint is simply dropped and recreated. UUIDs can be generated anywhere, cannot be guessed, and do not reveal how many bookings or users exist. The cost (16 bytes vs 8) does not matter at this scale.

## 9. How to explain this phase in an interview

"I designed the schema before any business logic and pushed the critical invariants into PostgreSQL: an exclusion constraint for double booking, composite foreign keys for tenant isolation, a unique constraint for one check-in per booking, and check constraints for valid states. The application adds friendly validation on top, but correctness does not depend on every code path remembering to check."
