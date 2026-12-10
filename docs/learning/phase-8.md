# Phase 8 – Security hardening and the full test pass

Goal: attack my own app systematically, fix what breaks, and write down every control and its proof.

Reference documents written in this phase:
- [`docs/security.md`](../security.md): every risk from the brief, the control, the code, and the test that proves it, plus an honest list of limitations.
- [`docs/testing.md`](../testing.md): how to run the tests, what each suite proves, measured results, and bugs the tests found.

## 1. What was added

| Change | Why |
|---|---|
| `tests/test_security.py` (29 tests) | Attack sweeps: a student calls 24 staff/admin endpoints, a manager calls 13 admin endpoints, another university's admin probes 22 endpoints with real ids, plus other users' data, garbage input, injection strings, XSS payloads, floods, CORS and cookie flags |
| CSP on API responses | `Content-Security-Policy: default-src 'none'` on JSON responses: even if a browser were tricked into rendering one, it could run nothing. `/docs` is excluded because Swagger UI needs its scripts |
| NUL bytes refused | PostgreSQL cannot store `\0` in text; before, such input caused a 500. Now bodies get 422 and URLs 400 |
| LIKE wildcards escaped | Searching for `%` matched everything. Not SQL injection (values are always parameters), but wrong behaviour. `app/utils/search.py` escapes `%`, `_` and `\` |
| Manual check-in returns 404 for bookings you cannot manage | Same rule as every other booking endpoint, so ids are never confirmed |
| `DOCS_ENABLED` setting | `/docs` can be switched off |
| Dependency audit | `pip-audit` (backend lock file) and `npm audit` (frontend): no known vulnerabilities on 11 Dec 2026 |

## 2. How to run the security tests

```
cd backend
```

```
uv run pytest tests/test_security.py -v
```

## 3. Key concepts

- **Defence in depth:** several independent layers (schema validation, permission dependency, scope check in the service, tenant filter in the query, composite foreign key in the database). A bug in one layer is caught by the next.
- **IDOR (insecure direct object reference):** using someone else's id in a URL. Stopped by scope checks; the answer is 404 so ids are not confirmed.
- **Fail closed vs fail open:** most checks fail closed (deny on doubt). The rate limiter deliberately fails open when Redis is down; that choice is written down.
- **Testing like an attacker:** instead of only checking that allowed actions work, loop over every endpoint with the wrong role or the wrong tenant and assert that each one refuses.

## 4. Interview questions

**1. How do you know a student cannot reach admin features?**
Not by checking the UI. `test_student_is_refused_every_staff_and_admin_endpoint` loops over 24 staff and admin endpoints with a real student token and asserts 403 for each. The permission is a FastAPI dependency, so it runs before any endpoint code.

**2. How do you prevent one university from seeing another's data?**
Every query is filtered by the caller's tenant, lookups of another tenant's ids return 404, and composite foreign keys stop cross-tenant rows in the database itself. A test logs in as another university's admin and tries 22 endpoints with real ids from the first university: every one returns 404, and every list comes back empty.

**3. Is your search vulnerable to SQL injection?**
No: SQLAlchemy sends user input as bound parameters, never as SQL text, and a test sends classic payloads like `' OR 1=1 --` and `"; DROP TABLE bookings; --`. The tests did find that `%` and `_` acted as LIKE wildcards, so I escape them; that was a correctness bug, not an injection.

**4. What would you do with more time?**
Multi-factor authentication for admins, email verification and password reset by email, per-account lockout with notifications, and a proper secrets manager in production instead of environment variables in a file.

**5. What is a security trade-off you made consciously?**
The rate limiter fails open if Redis is unavailable, so a cache outage cannot lock every user out; logins still require the right password, and the event is logged. Another: QR tokens are stored in plain text so students can show them again, which is acceptable because redeeming one needs a manager account for that resource.

## 5. How to explain this phase in an interview

"I wrote attack-style tests that sweep every endpoint with the wrong role, the wrong tenant and hostile input. They found real issues, such as unescaped LIKE wildcards and a 500 on NUL bytes, which I fixed. Every control is documented with the file that implements it and the test that proves it, along with the limitations I accepted."
