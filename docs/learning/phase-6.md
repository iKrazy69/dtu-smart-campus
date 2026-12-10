# Phase 6 – The React frontend

Goal: a responsive web app for all three roles that looks like a real product and uses every API from Phases 3–7.

## 1. Run it

Three terminals (the database and Redis are already running as brew services):

1. API, from `backend/`:
   ```
   uv run uvicorn app.main:app --reload
   ```
2. Worker (emails, reminders, no-shows), from `backend/`:
   ```
   uv run celery -A app.tasks.celery_app worker -B --loglevel=info
   ```
3. Frontend, from `frontend/` (first time: `npm install`):
   ```
   npm run dev
   ```

Open http://localhost:5173 and sign in with a demo account, e.g. `student@dtu.example` / `DemoStudent#2026` (also `manager@...` / `DemoManager#2026`, `admin@...` / `DemoAdmin#2026`).

Other commands in `frontend/`: `npm test` (Vitest), `npm run lint` (oxlint), `npm run build` (production files in `dist/`).

## 2. Tools and why

| Tool | Why |
|---|---|
| React 19 + Vite | The spec's choice. Vite starts instantly and rebuilds on save |
| Tailwind CSS 4 (`@tailwindcss/vite`) | Utility classes; one design system without writing CSS files |
| React Router 8 | Pages and URLs (`/resources/:id`, `/manage/checkin?token=...`) |
| Axios | API calls, with interceptors for the token and automatic refresh |
| Vitest + React Testing Library + jsdom | Vitest is Vite's own test runner (same config, no Babel setup). RTL tests what the user sees |
| oxlint | The linter that the current Vite template ships with; much faster than ESLint, includes the React hooks rules |

No chart library, no state library, no UI kit: charts are CSS bars, state is React state and context. Fewer dependencies, less to explain.

## 3. Structure (`frontend/src`)

```
api/client.js        Axios instance, in-memory access token, single-flight refresh on 401
api/index.js         every endpoint as a function
auth/                AuthProvider (session on page load, login, logout), route guards
components/ui/       design system: Button, Field/Input/Select, Card, Badge, Modal,
                     Table, Tabs, StatCard, BarChart, States (loading/empty/error), Toast
components/          BookingCard, SlotGrid, QrModal, ResourceCard, layouts
lib/                 date/time-zone helpers, slot-selection logic, useApi hook
pages/               one file per page; manage/ for managers, admin/ for admins
test/                test setup and a render helper with fake auth
```

## 4. Pages

| Who | Pages |
|---|---|
| Everyone | Landing, Sign in, Create account |
| Student (and everyone signed in) | Dashboard, Find a resource (search + filters), Resource details with availability calendar and booking form, Booking confirmation with QR, My bookings (cancel, QR), Waitlist (accept/decline offers), Notifications, Settings (name, password) |
| Manager | Approvals & bookings (approve, reject, cancel, manual check-in, waitlist view), Check-in (QR link or pasted code, recent check-ins), Resources (weekly hours, blocked times), Analytics for their resources |
| Admin | All of the above for the whole university, plus resource and category editing, manager assignment, Users (create, change role, deactivate), Audit log, Booking rules in Settings, CSV export |

The menu only shows what your permissions allow, and the route guards show "no access" for the rest. This is convenience: the API enforces every rule itself.

## 5. Important details

- **Where the tokens live.** The access token is a variable inside `api/client.js` (memory only). On page load the app calls `/auth/refresh`; the httpOnly cookie proves the session and a new access token comes back. If the browser has no `csrf_token` cookie, there was never a session, so that call is skipped.
- **One refresh at a time.** If three requests fail with 401 together, they all wait for the same refresh promise. Three parallel refreshes with one rotating token would look like theft to the server (Phase 3) and log the user out.
- **Same origin.** Vite's dev server forwards `/api` to `localhost:8000`, and nginx does the same in Docker (Phase 9). The browser only ever talks to one origin, so `SameSite=Strict` cookies work and CORS is not needed.
- **Time zones.** All times come from the API in UTC and are shown in the university's zone (`user.tenant.timezone`) with `Intl.DateTimeFormat`, not the browser's zone. Times typed into forms (blocked periods) are converted from the university's zone to UTC by `zonedLocalToIso` (tested with Kolkata and with London's summer time).
- **Slot picker.** Click a start slot, then an end slot. `describeSelection` decides whether the range can be booked, can only go on the waitlist (part of it is taken), or is not allowed (past, blocked, or your own booking).
- **No HTML injection.** React escapes all text. The QR SVG is shown as `<img src="data:image/svg+xml,...">`, never with `dangerouslySetInnerHTML`.
- **States everywhere.** Every list has loading, empty and error states; forms show the API's error message (`errorMessage()` turns `{"error": {...}}` into one sentence).
- **`useApi`** loads data when the page opens or its inputs change, ignores answers to outdated requests, and refreshes in the background after an action.

## 6. Tests (33)

| File | Checks |
|---|---|
| `lib/slots.test.js` | Selecting, extending and resetting ranges; book vs waitlist vs not allowed |
| `lib/format.test.js` | Kolkata and London conversions, local dates, month ends, durations |
| `api/client.test.js` | Token header; three 401s cause exactly one refresh and all three retry; failed refresh ends the session; error messages |
| `auth/guards.test.jsx` | Anonymous users are sent to sign in; permissions hide pages |
| `pages/Login.test.jsx` | Signing in sends the chosen university; API errors are shown; button disabled until filled |
| `components/BookingCard.test.jsx` | Local times; Cancel and Show QR appear only when the API says they are allowed |
| `components/SlotGrid.test.jsx` | Accessible labels, disabled past slots, selection state |

Beyond the unit tests, the whole app was clicked through in headless Chrome against the real API (student booking with QR, manager approvals and check-in, admin analytics, users and audit log, and a phone-sized screen). The screenshots in `docs/screenshots/` come from that run and show seeded demo data.

## 7. Interview questions

**1. Where do you store the JWT in the browser, and why?**
The short-lived access token only in a JavaScript variable, the refresh token in an httpOnly, SameSite=Strict cookie. Nothing sensitive is in localStorage, so an XSS bug cannot simply read a long-lived token from storage. After a reload the cookie gets a fresh access token from `/auth/refresh`.

**2. What happens when the access token expires while the user is working?**
The next request gets 401. The Axios response interceptor starts one refresh (other failing requests wait for the same promise), stores the new token and replays the original requests. If the refresh fails, the session-expired handler sends the user to sign in.

**3. How do you keep the UI in sync with the server's rules?**
The server computes per-booking flags such as `can_cancel`, `can_review` and `has_qr` for the current user, and the UI only shows buttons based on them. Validation messages come straight from the API. Route guards use the permissions list from `/auth/me`. There is one source of truth: the backend.

**4. How do you handle time zones in the frontend?**
Everything travels as UTC ISO strings. Display uses `Intl.DateTimeFormat` with the university's IANA zone, so a student abroad still sees the campus opening hours. For input, a small helper converts "local time in the university's zone" to UTC, and it is tested against a zone with daylight saving time.

**5. How did you test the frontend?**
Pure logic (slot selection, time zones) with plain unit tests; components with React Testing Library, querying by role and label like a user would; the Axios refresh logic with a fake adapter that simulates 401s; and a scripted run in headless Chrome against the real API to catch integration problems.

## 8. How to explain this phase in an interview

"The frontend is React with Vite, Tailwind and React Router, with a small in-house design system and no extra libraries. Auth uses an in-memory access token and an httpOnly refresh cookie with a single-flight refresh interceptor. The server decides what each user may do and returns flags the UI simply follows. Times are shown in the university's time zone. It is covered by unit and component tests, and I clicked through every role in headless Chrome against the real API."
