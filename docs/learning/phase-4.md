# Phase 4 – Resources, categories, schedules, blocks and policies

Goal: admins describe what can be booked and the rules; managers look after the hours and closures of their own resources; everyone can browse.

## 1. Endpoints

| Method and path | Permission | What |
|---|---|---|
| `GET /api/v1/categories` | `resources:read` | List categories |
| `POST /PATCH /DELETE /api/v1/categories[/{id}]` | `resources:write` (admin) | Manage categories; delete refuses (409) while resources use it |
| `GET /api/v1/resources` | `resources:read` | Filters: `category_id`, `q` (name/building/location), `min_capacity`, `status`, `managed=true`; paginated |
| `GET /api/v1/resources/{id}` | `resources:read` | One resource, with its managers and `can_manage` for the caller |
| `POST /PATCH /api/v1/resources[/{id}]` | `resources:write` (admin) | Create or edit |
| `PUT /api/v1/resources/{id}/managers` | `resources:write` (admin) | Replace the list of managers (users must have the manager role) |
| `GET /api/v1/resources/{id}/schedule` | `resources:read` | Hours for each weekday (`custom: true` where overridden) |
| `PUT /api/v1/resources/{id}/schedule` | `resources:schedule` + manages it | Replace the custom weekday hours |
| `GET /api/v1/resources/{id}/blocks` | `resources:read` | Blocked periods |
| `POST /api/v1/resources/{id}/blocks` | `resources:schedule` + manages it | Block a period; 409 lists clashing bookings unless `cancel_conflicting=true` |
| `DELETE /api/v1/resources/{id}/blocks/{block_id}` | `resources:schedule` + manages it | Remove a block |
| `GET /api/v1/policies` | `resources:read` | The tenant's booking rules |
| `PUT /api/v1/policies` | `policies:manage` (admin) | Change the rules |

## 2. Files

| File | Job |
|---|---|
| `app/services/scope.py` | "Which objects may this user touch?" – `can_manage`, `require_can_manage`, `get_visible_resource` |
| `app/services/resources.py` | Categories, resources, managers, schedules, blocks |
| `app/services/policies.py` | `effective_policy()` (pure function) and policy updates |
| `app/services/notifications.py` | Adds notification rows (used when a block cancels bookings) |
| `app/api/routes/resources.py`, `policies.py` | HTTP layer only: parse input, call the service, shape output |
| `tests/test_resources.py` | 21 tests for this phase |

## 3. Ideas worth understanding

**Permission + scope, two separate checks.** A manager has `resources:schedule`, so the endpoint lets them in. The service then checks `resource_managers` to confirm they manage *this* resource; if not, 403. An admin passes both checks for every resource in their tenant.

**Effective policy.** The tenant policy holds defaults (max 240 min, buffer 0, ...). A resource can override some of them (a lab might allow 3 hours max and need a 15-minute buffer). `effective_policy(policy, resource)` merges them. It touches no database, so it is tested with plain objects, quickly.

**Hiding instead of refusing.** Inactive resources do not appear for students, and asking for one by id returns 404, exactly like a resource from another university.

**Blocks lock the resource row.** Creating a block uses `SELECT ... FOR UPDATE` on the resource. The booking engine (Phase 5) takes the same lock, so a booking cannot slip in between "check for clashing bookings" and "insert the block".

**Clashes are explicit.** If a block overlaps bookings, the API answers 409 with the list. The manager must resend with `cancel_conflicting=true`. Then the bookings are cancelled, the owners get a notification, and everything is written to the audit log in the same transaction.

**Aware datetimes only.** Request fields use Pydantic's `AwareDatetime`, so `2030-01-01T10:00:00` (no time zone) is rejected with 422. That removes a whole class of "which time zone did you mean?" bugs.

## 4. Try it in /docs

1. Log in as `admin@dtu.example` / `DemoAdmin#2026`, Authorize.
2. `POST /categories` `{"name": "Seminar halls"}`, copy the `id`.
3. `POST /resources` with that `category_id`, a `name` and a `capacity`.
4. `GET /users?role=manager`, then `PUT /resources/{id}/managers` with that manager's id.
5. Log in as `manager@dtu.example` / `DemoManager#2026` and `GET /resources?managed=true`.

## 5. Interview questions

**1. How do you stop a manager from editing a resource they do not manage?**
Two layers. The route requires the `resources:schedule` permission, which every manager has. The service then checks the `resource_managers` table for this user and this resource and returns 403 otherwise. Permissions describe actions; the scope check describes objects. Both run on the server.

**2. Why is `effective_policy` a pure function?**
Merging defaults and overrides is logic that is easy to get subtly wrong (for example a resource maximum smaller than the tenant minimum). Keeping it free of database access means it can be tested with plain objects in milliseconds, and every caller (booking, availability, cancellation) uses the same rules.

**3. What happens when maintenance is scheduled over existing bookings?**
The request is refused with 409 and a list of the affected bookings, so nothing is cancelled by accident. If the manager confirms with `cancel_conflicting=true`, the bookings are cancelled, owners are notified, and the block is created, all in one transaction and under a row lock on the resource so no new booking can appear meanwhile.

**4. Why return 404 rather than 403 for another tenant's resource?**
A 403 would confirm that the id exists in some other university. 404 reveals nothing. Inside a tenant, where everyone can see the resource anyway, 403 is used because it is more helpful.

**5. Why reject datetimes without a time zone?**
"10:00" means different moments in Delhi and London. Requiring an offset in every request, storing UTC, and converting to the tenant's zone only for opening hours and display avoids silent off-by-hours bugs.

## 6. How to explain this phase in an interview

"Resources carry their own optional overrides of the tenant's booking policy, merged by one pure function. Authorisation is two-step: a permission for the kind of action and a scope check for the specific object, with managers limited to resources assigned to them. Blocking a period over existing bookings is explicit and atomic: the API lists the clashes first and only cancels them when asked, under a row lock."
