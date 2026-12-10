# Phase 3 – Authentication, roles and permissions

Goal: users can register, log in, stay logged in safely, and log out. Every endpoint knows who is calling, which university they belong to, and what they are allowed to do.

## 1. Endpoints

| Method and path | Who | What |
|---|---|---|
| `GET /api/v1/tenants/public` | anyone | Universities for the login dropdown |
| `POST /api/v1/auth/register` | anyone | Create a **student** account |
| `POST /api/v1/auth/login` | anyone | Returns an access token, sets the refresh and CSRF cookies |
| `POST /api/v1/auth/refresh` | cookie + CSRF header | New access token, new refresh cookie (rotation) |
| `POST /api/v1/auth/logout` | cookie + CSRF header | Revokes the session, clears cookies |
| `GET /api/v1/auth/me` | logged in | Current user, tenant and permissions |
| `GET/PATCH /api/v1/users/me` | logged in | Read or change own name |
| `POST /api/v1/users/me/password` | logged in | Change password, logs out every session |
| `GET/POST /api/v1/users` | admin | List (filter, search, paginate) and create users in own tenant |
| `GET/PATCH /api/v1/users/{id}` | admin | View or change name, role, active flag |

## 2. Try it

Start the server (`uv run uvicorn app.main:app --reload`) and open http://localhost:8000/docs.

1. `POST /auth/login` with
   `{"tenant_slug": "dtu", "email": "admin@dtu.example", "password": "DemoAdmin#2026"}`.
   Copy `access_token` from the response.
2. Click **Authorize** (top right), paste the token, close.
3. `GET /users` now works. Log in as `student@dtu.example` / `DemoStudent#2026` instead and the same call returns 403.

The demo accounts are created by `uv run python -m app.seed` (made-up data, two tenants: `dtu` and `sample-uni`).

## 3. Where each token lives and why

| Token | Lifetime | Stored | Sent as |
|---|---|---|---|
| Access token (JWT) | 15 min | In memory in the React app (Phase 6) | `Authorization: Bearer ...` |
| Refresh token (random string) | 7 days | `httpOnly` cookie, path `/api/v1/auth`; the DB stores only its SHA-256 hash | Cookie, only to `/auth/*` |
| CSRF token | 7 days | Normal cookie readable by JavaScript | Copied into the `X-CSRF-Token` header |

- **Not localStorage**: any injected script (XSS) can read localStorage. It cannot read an `httpOnly` cookie, and an access token in memory disappears when the tab closes.
- **Short access token**: if one leaks, it works for at most 15 minutes. It is checked without a database lookup of the token itself.
- **The user is still loaded on every request**: so deactivation or a role change works immediately, not after 15 minutes.

## 4. Refresh token rotation and theft detection

```
login        -> A          (family F)
refresh A    -> B, A revoked
refresh B    -> C, B revoked
refresh A    -> A is already revoked = someone replayed an old token
                -> revoke the whole family F (C dies too), write an audit log entry
```

An attacker who stole an old refresh token can use it at most once before the real user's next refresh exposes the theft, and then both are logged out. Trade-off: two browser tabs refreshing at the same instant with the same token would also trigger this. The React app will avoid that by sending only one refresh at a time.

## 5. CSRF (cross-site request forgery)

The browser sends cookies automatically, so a malicious site could try to make your browser call `/auth/refresh`. Three layers stop that:
1. Cookies are `SameSite=Strict`: browsers do not attach them to requests started by other sites.
2. Double submit: the request must carry an `X-CSRF-Token` header equal to the `csrf_token` cookie. Another site cannot read our cookies, so it cannot build that header.
3. JSON bodies need `Content-Type: application/json`, which a plain HTML form on another site cannot send.

All other endpoints use the `Authorization` header, which browsers never add automatically, so they are not exposed to CSRF.

## 6. Roles, permissions and scope

- A **permission** answers "may this role do this kind of action?" (`users:manage`, `bookings:review`, ...). Stored in `roles`, `permissions`, `role_permissions`, mirrored in `app/core/permissions.py`.
- A **scope check** in the service answers "on which objects?": admin = whole tenant, manager = only assigned resources, student = own bookings.
- `require_permission(Perm.USERS_MANAGE)` is a dependency; the endpoint does not even run without it.
- Another tenant's user id returns **404**, not 403: we do not confirm that the id exists.

## 7. Other protections in this phase

- **Argon2** password hashing (`argon2-cffi`): salted and deliberately slow and memory-hungry, so stolen hashes are expensive to crack. Old hashes are upgraded on login if the settings change.
- **Same error for "no such email" and "wrong password"**, and a dummy hash check for unknown emails so the response time does not reveal which emails exist.
- **Rate limits** in Redis: 10 login attempts per minute per IP and per email, plus limits on register and refresh. Returns 429 with `Retry-After`. If Redis is down, requests are allowed and a warning is logged ("fail open"), because locking everyone out is worse for a booking system. Login still requires the right password.
- **Registration always creates a student**. Request bodies reject unknown fields, so sending `"role": "admin"` gives 422.
- **Optional email domain lock** per tenant (`allowed_email_domain`).
- **Audit log** for registration, login, failed login, token reuse, user changes and password changes.
- **An admin cannot demote or deactivate themselves**, so a tenant cannot lose its last admin by accident.
- **Deactivation and password change revoke all refresh tokens.**

## 8. Tests

`tests/test_auth.py` and `tests/test_users_rbac.py` cover: register (success, duplicate in any letter case, weak password, role injection, unknown tenant, domain lock), login (success, cookie flags, identical errors, tenant scoping, deactivated), eight kinds of bad access token (expired, wrong secret, `alg: none`, wrong type, wrong tenant, unknown user, missing expiry, garbage), refresh rotation, reuse detection, expired refresh, missing or wrong CSRF, logout, rate limiting, Redis down, admin-only endpoints for student and manager, cross-tenant 404s, immediate effect of deactivation and role change, and password change.

```
uv run pytest tests/test_auth.py tests/test_users_rbac.py -v
```

## 9. Common errors

| Symptom | Cause |
|---|---|
| 401 on every call in /docs | Token expired after 15 minutes. Log in again and re-authorize. |
| 403 `CSRF check failed` on `/auth/refresh` | The `X-CSRF-Token` header is missing or does not match the cookie. Swagger UI cannot send it; use the React app or curl. |
| 429 `rate_limited` | Too many attempts in a minute. Wait for `Retry-After` seconds. |
| 422 on register with a correct-looking body | Password shorter than 10 characters, an extra field, or a slug with capitals. |

## 10. Interview questions

**1. Why both an access token and a refresh token?**
The access token is short-lived and verified by signature alone, so it is fast and limits damage if leaked. The refresh token is long-lived but only ever sent to one path, stored as an `httpOnly` cookie, kept hashed in the database, and can be revoked. Together they give long sessions without long-lived bearer tokens.

**2. Why not keep the JWT in localStorage?**
Any script running on the page can read localStorage, so a single XSS bug would leak every user's token. The access token is kept in memory and the refresh token in an `httpOnly` cookie that JavaScript cannot read.

**3. What is refresh token rotation with reuse detection?**
Every refresh returns a new refresh token and revokes the old one, linking them in a family. If a revoked token is presented again, someone has a copy, so the whole family is revoked and the event is audited. A stolen token is detected the first time either party uses it after the other.

**4. How do you protect the cookie-based endpoints from CSRF?**
`SameSite=Strict` cookies, plus a double-submit token: the client must echo the readable `csrf_token` cookie in an `X-CSRF-Token` header, which another origin cannot do. Endpoints that use the `Authorization` header are not CSRF-prone because browsers never attach that header automatically.

**5. How is authorisation enforced, and why does a cross-tenant lookup return 404?**
A dependency checks the role's permission before the endpoint runs; the service then limits the query to the caller's tenant (and, later, to a manager's own resources). Returning 404 instead of 403 for another tenant's object avoids confirming that the id exists. Hiding buttons in the UI is only cosmetic; every rule is on the server.

## 11. How to explain this phase in an interview

"Login returns a 15-minute JWT that the frontend keeps in memory, plus a rotating refresh token in an httpOnly, SameSite=Strict cookie. Only a hash of the refresh token is stored, every refresh rotates it, and replaying an old one revokes the whole session family. Passwords use Argon2, login is rate-limited in Redis, and authorisation is a permission check plus a tenant-scoped query on the server, with tests for each attack I could think of."
