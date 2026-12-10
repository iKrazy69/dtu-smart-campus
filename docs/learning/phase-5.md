# Phase 5 – Availability calendar and the booking engine

Goal: users see which slots are free, book one, and two people can never get the same slot, even when they click at the same instant.

## 1. Endpoints

| Method and path | Who | What |
|---|---|---|
| `GET /api/v1/resources/{id}/availability?date=YYYY-MM-DD` | everyone | Slot grid for one local date: `available`, `booked`, `mine`, `blocked`, `held`, `past` |
| `POST /api/v1/bookings` | `bookings:create` | Book; `confirmed`, or `pending` when the resource needs approval |
| `GET /api/v1/bookings/me?scope=upcoming\|past\|all` | logged in | Own bookings |
| `GET /api/v1/bookings/{id}` | owner, its managers, admin | One booking (404 for anyone else) |
| `POST /api/v1/bookings/{id}/cancel` | owner (before the deadline), its managers, admin | Cancel |
| `GET /api/v1/bookings` | `bookings:review` | Managers: their resources. Admins: everything. Filters: status, resource, time range |
| `POST /api/v1/bookings/{id}/approve` and `/reject` | `bookings:review` + manages it | Decide a pending request |
| `GET /api/v1/bookings/export.csv` | `reports:export` (admin) | CSV download |

Each booking in a response carries `can_cancel`, `can_review` and `has_qr`, computed for the person asking, so the frontend never re-implements the rules.

## 2. Creating a booking, step by step (`app/services/bookings.py`)

1. **Lock the resource row** with `SELECT ... FOR UPDATE`. Another request for the same resource now waits here until this one finishes. Requests for different resources are not affected.
2. **Time rules (422 when broken):** start in the future; not further ahead than `advance_booking_days`; duration between min and max; start and end on the slot grid (e.g. :00 or :30); inside the opening hours of that local day (custom weekday hours win over the default hours); attendees not above capacity.
3. **Limits (409):** a non-admin user may hold at most `max_active_bookings_per_user` upcoming bookings.
4. **Clashes (409):** a blocked period, a waitlist offer held for someone else, or another booking. Overlap uses the range `[start, end + buffer)` against each existing booking's `[start, buffer_end)`, so the buffer gap is kept on both sides.
5. **Insert** with status `confirmed` (plus a random check-in token) or `pending` (if the resource needs approval and the user does not manage it).
6. **Notification + audit log** rows in the same transaction, then commit.
7. If PostgreSQL still raises `23P01` (exclusion violation) or `40P01` (deadlock), roll back and answer **409**. With the lock in step 1 this should not happen, but the constraint is the final guarantee.

## 3. Proof that it works under pressure

- `test_simultaneous_bookings_through_the_service`: 10 threads, each with its own database session, wait at a barrier and then call `create_booking` for the same slot. Result: exactly 1 created, 9 conflicts, 1 row in the table.
- `test_simultaneous_bookings_through_the_api`: 8 separate HTTP clients with their own tokens fire `POST /bookings` together. Result: one `201`, seven `409`.
- `test_simultaneous_conflicting_inserts_only_one_wins` (Phase 2): raw SQL inserts without the lock. Still one row; some losers get `40P01` instead of `23P01`, which is why the service takes the lock.

## 4. Other details

- **Availability is never cached.** It is computed from the current rows each time, with the same rules the booking engine uses.
- **Approval flow:** a pending booking already holds the slot (nobody else can take it while it is being reviewed). The resource's managers get an `approval_needed` notification; if it has no managers, the tenant's admins get it.
- **Cancellation rules** live in one function, `cancel_allowed`, used both to enforce and to compute `can_cancel`.
- **CSV injection:** a cell starting with `=`, `+`, `-` or `@` could run as a formula in Excel. The export prefixes such cells with `'`.
- **Faster tests:** Argon2 settings are configurable; the tests use a cheap setting (production keeps the strong default). The suite went from about 90 s to about 20 s on the cloud test machine.

## 5. Interview questions

**1. Two students press "Book" for the same room at the same moment. What happens?**
Both requests reach `create_booking`. The first takes a row lock on the resource with `SELECT ... FOR UPDATE`; the second waits. The first passes the checks, inserts and commits, which releases the lock. The second then sees the new booking in its overlap check and gets a 409. Underneath, the exclusion constraint would reject the second insert even if the lock were missing. Tests run this race with 10 threads and 8 HTTP clients.

**2. Why both a row lock and an exclusion constraint?**
The constraint guarantees correctness but cannot give a friendly message for blocks or waitlist holds (those are in other tables), and under heavy racing PostgreSQL may resolve conflicts through deadlock detection, which waits about a second. The lock makes requests for one resource queue up cleanly and lets the service check everything with consistent data. The constraint stays as the safety net.

**3. How do you handle time zones for opening hours?**
Hours like "08:00–20:00" are stored as local times and the tenant has an IANA time zone. For a requested date the service builds the local open and close moments with `zoneinfo` and converts them to UTC, then compares with the UTC booking times. Everything stored is UTC.

**4. Why does a pending booking block the slot?**
Otherwise two people could request the same slot and the manager would have to choose and reject one, or worse, approve both. Holding the slot while pending keeps the "never double booked" rule simple: every slot-holding status is in the exclusion constraint.

**5. Why compute `can_cancel` on the server?**
The rules (owner vs manager, deadline, status, already started) must be enforced on the server anyway. Returning the result means the frontend shows or hides the button using exactly the same logic, and there is only one place to change it.

## 6. How to explain this phase in an interview

"Booking runs in one transaction: lock the resource row, validate time rules in the tenant's time zone, check blocks, waitlist holds and overlaps including buffer time, insert, notify, audit, commit. A PostgreSQL exclusion constraint backs it up. I proved it with concurrency tests at three levels: raw SQL, the service with real threads, and the HTTP API with parallel clients. Each time exactly one booking survives."
