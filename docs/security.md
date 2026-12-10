# Security

How each risk from the project brief is handled, where the code is, and which test proves it. Everything here is enforced on the server; the frontend only hides what a user cannot do.

## Controls

| Risk | Control | Code | Tests |
|---|---|---|---|
| Stolen password database | Argon2id hashing (argon2-cffi defaults: time cost 3, 64 MiB), automatic rehash when settings change | `app/core/security.py` | `test_register_creates_a_student` checks the `$argon2` hash |
| Guessing which emails exist | Same message for "no such user" and "wrong password", and a dummy hash check so both take similar time | `app/services/auth.py` | `test_login_wrong_password_and_unknown_email_look_the_same` |
| Brute force / floods | Redis fixed-window limits: login (per IP and per email), register, refresh, booking creation | `app/core/rate_limit.py`, routes | `test_login_is_rate_limited`, `test_booking_creation_is_rate_limited` |
| Stolen access token | 15-minute JWT (HS256), checked for signature, expiry, type and tenant; user reloaded on every request | `app/core/security.py`, `app/api/deps.py` | 8 bad-token cases in `test_bad_access_tokens_are_rejected` (expired, wrong secret, `alg: none`, ...) |
| Stolen refresh token | httpOnly cookie, path `/api/v1/auth`, SHA-256 hash in DB, rotation on every use, reuse revokes the whole family | `app/services/auth.py` | `test_reusing_an_old_refresh_token_revokes_the_whole_family` |
| XSS stealing tokens | No tokens in localStorage; access token in memory only; React escapes output; no `dangerouslySetInnerHTML`; QR shown as `<img>` | `frontend/src/api/client.js` | `test_script_tags_are_stored_and_returned_as_plain_json_text` |
| XSS via API responses | JSON only, `X-Content-Type-Options: nosniff`, `Content-Security-Policy: default-src 'none'` on API responses; the frontend's CSP is set by nginx (Phase 9) | `app/core/middleware.py` | same test |
| CSRF | Cookies are `SameSite=Strict`; the two cookie endpoints (refresh, logout) also need a double-submit `X-CSRF-Token`; all other endpoints use the `Authorization` header | `app/api/routes/auth.py` | `test_refresh_requires_csrf_header`, `test_logout_requires_csrf` |
| CORS abuse | Only origins in `CORS_ORIGINS`; in production the app is same-origin behind nginx | `app/main.py` | `test_cors_allows_only_the_configured_origin` |
| Privilege escalation | Role permissions checked by a dependency before the endpoint runs; registration always creates students; unknown body fields rejected | `app/api/deps.py`, `app/core/permissions.py` | `test_student_is_refused_every_staff_and_admin_endpoint` (24 endpoints), `test_manager_is_refused_every_admin_endpoint` |
| Acting on someone else's objects (IDOR) | Scope checks in services: managers only their resources, students only their bookings; hidden objects give 404 | `app/services/scope.py` | `test_other_users_booking_waitlist_and_notifications_are_hidden`, `test_manager_cannot_act_on_resources_they_do_not_manage` |
| Cross-tenant access | Every query filtered by tenant; composite foreign keys `(tenant_id, id)` in the database | services, `alembic/versions/0001_initial_schema.py` | `test_admin_of_another_university_sees_nothing` (22 probes), `test_booking_cannot_mix_tenants` |
| SQL injection | SQLAlchemy ORM with bound parameters only; no SQL built from strings; LIKE wildcards in search text escaped | `app/utils/search.py` | `test_injection_strings_are_just_text` |
| Bad input | Pydantic schemas with limits on every field; aware datetimes only; NUL bytes refused in bodies and URLs; request body limit 1 MiB | `app/schemas/`, `app/core/middleware.py`, `app/main.py` | `test_garbage_booking_input_is_rejected_cleanly` (9 payloads), `test_nul_bytes_in_urls_and_bodies_are_refused`, `test_oversized_request_body_is_refused` |
| CSV formula injection | Cells starting with `= + - @` are prefixed with `'` in exports | `app/services/bookings.py` | `test_csv_export_is_admin_only_and_escapes_formulas` |
| Leaking internals | Generic 500 message with a request id; traceback only in server logs; validation errors never echo values | `app/core/errors.py` | `test_unexpected_error_hides_details`, `test_register_validates_input` |
| Clickjacking, sniffing, referrers | `X-Frame-Options: DENY`, `nosniff`, `Referrer-Policy`, `Cross-Origin-Opener-Policy`; HSTS in production | `app/core/middleware.py` | `test_every_response_has_request_id_and_security_headers` |
| Secrets in git | Settings from environment variables; `.env` ignored by git; only `.env.example`; production refuses the dev JWT secret and non-secure cookies | `app/core/config.py`, `.gitignore` | `test_production_refuses_the_development_jwt_secret`, `test_cookies_are_secure_when_configured` |
| QR forgery / reuse | 256-bit random token, only managers of that resource can redeem, time window, `UNIQUE (booking_id)` on check-ins, no personal data in the QR | `app/services/checkin.py` | `test_qr_check_in_rules`, `test_a_booking_can_be_checked_in_only_once` |
| Double booking | Exclusion constraint + row lock | `app/services/bookings.py` | three concurrency tests (see `docs/testing.md`) |
| Missing audit trail | Audit rows written in the same transaction as the change (logins, failed logins, token reuse, user, resource, booking, waitlist and policy changes) | `app/services/audit.py` | `test_failed_login_is_audited`, `test_audit_log_api` |
| Vulnerable dependencies | `pip-audit` on the locked backend packages and `npm audit` on the frontend | – | Both reported no known vulnerabilities on 11 Dec 2026 |

## Known limitations (honest list)

- **Rate limiter fails open.** If Redis is down, requests are allowed (logged). Chosen so that a cache outage does not lock everyone out; passwords are still checked.
- **Client IP behind proxies.** Rate limits use the client address that uvicorn sees. Behind nginx, uvicorn must run with `--proxy-headers` and trust only the proxy (done in the Docker setup), otherwise all users share one IP or can fake one.
- **QR tokens are stored in plain text** so students can show the QR again; they are useless without a manager account for that resource and are cleared when the booking ends.
- **No email verification or password reset by email yet.** Self-registration can be limited to a university email domain (`allowed_email_domain`).
- **No multi-factor authentication.**
- **Strict refresh rotation** means two tabs refreshing with the same token at the same instant would log the user out; the frontend prevents this inside one tab with a single in-flight refresh.
- **`/docs` is on by default** (`DOCS_ENABLED=true`). It only describes the API; every endpoint still needs a token. Set it to false if you prefer.
