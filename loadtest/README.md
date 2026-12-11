# Load tests (k6)

| Script | What it does |
|---|---|
| `browse.js` | Read traffic, ramping to 50 users: resources, availability, my bookings, unread count |
| `booking_race.js` | 5 rounds of 50 users booking the same slot at once: exactly one may win |
| `booking_flow.js` | 20 users booking and cancelling random slots for 60 s |
| `common.js` | Login and date helpers |

How to run them and the measured results: [`docs/load-testing.md`](../docs/load-testing.md). Raw output of the recorded run: `results/`.
