# Phase 11 – Load testing and final documentation

Goal: measure the system honestly under load, and document the project so a recruiter understands it in two minutes and an engineer can run it in ten.

## 1. What was done

- Three k6 scripts in `loadtest/`: read traffic up to 50 users, a 50-way race for the same slot (5 rounds), and 60 s of book-and-cancel traffic. The results, with the machine and settings they were measured on, are in [`docs/load-testing.md`](../load-testing.md).
- Final docs: [`README.md`](../../README.md), [`architecture.md`](../architecture.md), [`api.md`](../api.md), plus the earlier database, security, testing and deployment docs.
- Screenshots in `docs/screenshots/`, taken in headless Chrome against the real API with demo data.

## 2. Reading k6 output

| k6 line | Meaning |
|---|---|
| `http_reqs` | How many requests were sent, and per second |
| `http_req_duration` avg / med / p(90) / p(95) / max | Response times. p95 = 95 % of requests were faster than this. Averages hide slow outliers, so use p95 |
| `http_req_failed` | Share of responses k6 treats as failed (every 4xx/5xx by default). In the race test, the expected 409s show up here, so I use my own counters instead |
| `checks` | Your own assertions (`res.status === 201`) |
| thresholds ✓/✗ | Pass/fail rules (`p(95)<500`); k6 exits with an error if one fails, which makes it usable in CI |
| VUs | Virtual users: each loops through the script at the same time as the others |

## 3. Interview questions

**1. Did you load test it? What were the results?**
Yes, with k6, on a 2-vCPU cloud machine that also ran the database, Redis, the worker and k6 itself. 50 simultaneous browsing users: 11,264 requests, no errors, p95 144 ms. 50 users racing for one slot, five times: exactly one booking per slot, 245 conflicts, no server errors. Book-and-cancel traffic from 20 users: 2,218 bookings in a minute with a booking p95 of 347 ms. I am careful to say these numbers apply to that machine only.

**2. Why did you turn off rate limiting for the load test?**
All virtual users come from one IP address, so the per-IP limits would block them, which is the limiter working, not the application failing. I wanted to measure the booking engine and the database. The limiter has its own tests.

**3. Why is the race test slower than normal booking?**
All 50 requests want the same resource row. The row lock makes them queue, so the last one waits for the 49 before it. That is the price of correctness on one hot slot; different resources do not block each other.

**4. What would you change to handle 10× more traffic?**
Measure first from a separate machine against the deployed stack. Then: more uvicorn workers or API containers (stateless), connection pooling sized to PostgreSQL (or PgBouncer), cache resource lists and availability for a few seconds, add indexes found with `EXPLAIN ANALYZE` on real data, and separate the Celery worker from the API host.

**5. How do you document a project like this?**
A README that a recruiter can skim (problem, features, stack, screenshots, how to run, honest status), architecture and database docs with diagrams, an API overview pointing at the generated OpenAPI docs, security and testing docs that map each claim to code and tests, and learning notes per phase.

## 4. How to explain this phase in an interview

"I load-tested with k6: realistic browsing, a 50-way race on one slot, and continuous write traffic. The race never produced a double booking or a server error. I record the machine and settings with every number, and I can explain what the numbers do and do not show."
