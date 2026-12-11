# Load testing (k6)

Three k6 scripts in `loadtest/`. All numbers below are copied from real runs; the raw output and k6's JSON summaries are in `loadtest/results/`.

## Where and how it was measured

| | |
|---|---|
| Date | 11 December 2026, 02:21–02:26 IST |
| Machine | Linux cloud workspace: 2 vCPU (Intel Xeon @ 2.30 GHz), 7.8 GiB RAM. **Not** the MacBook and not a production server |
| Same machine ran | API, PostgreSQL 16.15, Redis 7.0.15, Celery worker, **and k6 itself** (k6 competes with the API for the 2 CPUs) |
| API | uvicorn with 2 workers (as in the Docker image), Python 3.12.3, access log off, log level WARNING |
| Data | Fresh database with the demo seed (2 universities, 12 resources, 364 bookings) |
| Rate limiting | **Off** (`RATE_LIMIT_ENABLED=false`): these tests measure the application, and the load comes from a single IP, which the limiter would block by design |
| k6 | v2.4.0 |

These numbers describe this setup only. They are not a capacity promise for any other machine.

## Results

### 1. Browsing (`browse.js`): read traffic

Each virtual user lists resources, opens one resource's availability for a random day, checks their bookings and unread count, then pauses 0.5–2.5 s (like a person). Load ramps 0 → 25 users, holds, then 25 → 50 users, holds, ramps down: 2 min 30 s in total.

| Metric | Value |
|---|---|
| Requests | 11,264 (74.5 per second) |
| Failed requests | 0 (0.00 %) |
| Checks passed | 11,263 of 11,263 |
| Response time avg / median | 42.94 ms / 23.04 ms |
| p90 / p95 | 96.38 ms / 143.76 ms |
| Max | 946.72 ms |
| Thresholds | p95 < 500 ms ✓, errors < 1 % ✓ |

The request rate is set by the pauses (think time), not by the server's limit. This test shows the response times at 50 simultaneous users; it does not find the maximum throughput.

### 2. The double-booking race (`booking_race.js`)

Five rounds. In each round, 50 virtual users send `POST /bookings` for **the same slot** at the same moment (250 requests in total).

| Metric | Value |
|---|---|
| Bookings created | **5** (exactly one per slot) |
| Refused with 409 Conflict | 245 |
| Any other status (5xx etc.) | **0** |
| Confirmed race bookings found in the database afterwards | 5 (checked through the API and with SQL) |
| Response time, all requests avg / p95 | 388.52 ms / 544.95 ms |
| Response time, the 201s only avg / p95 | 170.90 ms / 419.98 ms |

k6 reports `http_req_failed` as 96.83 % here because it counts every 409 as a failed request. In this test, 409 is the correct answer. The slower times are expected: every request for that slot waits its turn on the resource's row lock.

### 3. Booking and cancelling (`booking_flow.js`): write traffic

20 virtual users for 60 s, each repeatedly booking a random 30-minute slot on a random resource over two weeks, then cancelling it at once (which also runs the waitlist check).

| Metric | Value |
|---|---|
| Bookings created and cancelled | 2,218 |
| Refused with 409 (slot already taken) | 10 |
| Unexpected statuses | 0 |
| Requests | 4,456 (73.43 per second) |
| `POST /bookings` avg / median | 178.88 ms / 166.33 ms |
| `POST /bookings` p90 / p95 / max | 296.83 ms / 347.31 ms / 719.58 ms |
| All requests p95 | 332.20 ms |
| Threshold | `POST /bookings` p95 < 800 ms ✓ |

## Run it yourself

Install k6 on the Mac:

```
brew install k6
```

Start the API **without** rate limiting, in `backend/`:

```
RATE_LIMIT_ENABLED=false uv run uvicorn app.main:app --workers 2 --no-access-log
```

In `loadtest/` (with the demo seed loaded):

```
K6_NO_USAGE_REPORT=true k6 run browse.js
```

```
K6_NO_USAGE_REPORT=true k6 run booking_race.js
```

```
K6_NO_USAGE_REPORT=true k6 run booking_flow.js
```

Add `--summary-export results/<name>.json` to keep the numbers. `booking_race.js` uses a new slot five days ahead each time; run the seed again on a fresh database (or delete the race bookings) before repeating it on the same day. Against Docker, set `BASE_URL=http://localhost:8080`.

When you record new results, write down the machine, the date and the settings next to them, as above.

## What the numbers mean (and do not mean)

- Under 50 simultaneous browsing users on 2 shared vCPUs, 95 % of read requests finished in under 144 ms with no errors.
- Under a 50-way race for one slot, repeated five times, the system created exactly one booking per slot and never returned a server error.
- About 37 book-and-cancel pairs per second (2,218 in 60 s) were handled with a booking p95 of 347 ms.
- They do not show behaviour on other hardware, over a real network, with TLS, or with many more resources and years of bookings. A real capacity test would run k6 from a separate machine against the deployed stack.
