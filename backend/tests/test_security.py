"""Phase 8: attack-style tests across the whole API.

Each test plays an attacker: a student calling staff endpoints, an admin of
another university guessing ids, a user touching someone else's booking,
garbage and oversized input, injection strings, and request floods.
"""

import uuid
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest

from app.core.config import get_settings
from app.models import BlockedSlot, Notification, WaitlistEntry
from tests.factories import (
    assign_manager,
    make_booking,
    make_resource,
    make_tenant,
    make_user,
    token_headers,
)

API = "/api/v1"
TZ = ZoneInfo("Asia/Kolkata")
DAY = date.today() + timedelta(days=3)


def at(hour: int) -> datetime:
    return datetime.combine(DAY, time(hour, 0), tzinfo=TZ)


@pytest.fixture
def world(db):
    home = make_tenant(db, "home-sec")
    away = make_tenant(db, "away-sec")
    resource = make_resource(db, home, name="Main Hall")
    student = make_user(db, home)
    other_student = make_user(db, home)
    manager = make_user(db, home, role="manager")
    admin = make_user(db, home, role="admin")
    assign_manager(db, resource, manager)
    booking = make_booking(db, home, resource, student, at(10), at(11))
    block = BlockedSlot(
        tenant_id=home.id,
        resource_id=resource.id,
        start_at=at(15).astimezone(UTC),
        end_at=at(16).astimezone(UTC),
    )
    entry = WaitlistEntry(
        tenant_id=home.id,
        resource_id=resource.id,
        user_id=student.id,
        start_at=at(10).astimezone(UTC),
        end_at=at(11).astimezone(UTC),
        purpose="Waiting",
    )
    note = Notification(tenant_id=home.id, user_id=student.id, type="t", title="T", body="B")
    db.add_all([block, entry, note])
    db.commit()
    return {
        "db": db,
        "home": home,
        "away": away,
        "resource": resource,
        "category_id": resource.category_id,
        "student": student,
        "other_student": other_student,
        "manager": manager,
        "admin": admin,
        "away_admin": make_user(db, away, role="admin"),
        "booking": booking,
        "block": block,
        "entry": entry,
        "note": note,
    }


def staff_and_admin_calls(w):
    r, b = w["resource"].id, w["booking"].id
    slot = {"start_at": at(12).isoformat(), "end_at": at(13).isoformat()}
    return [
        ("get", "/bookings", None),
        ("post", f"/bookings/{b}/approve", {}),
        ("post", f"/bookings/{b}/reject", {}),
        ("post", f"/bookings/{b}/checkin", None),
        ("post", "/checkin/verify", {"token": "x" * 43}),
        ("get", "/checkins", None),
        ("get", "/waitlist", None),
        ("get", "/analytics/dashboard", None),
        ("put", f"/resources/{r}/schedule", {"days": []}),
        ("post", f"/resources/{r}/blocks", slot),
        ("delete", f"/resources/{r}/blocks/{w['block'].id}", None),
    ]


def admin_only_calls(w):
    r, c = w["resource"].id, w["category_id"]
    return [
        ("get", "/users", None),
        (
            "post",
            "/users",
            {"email": "x@example.com", "full_name": "X", "password": "Long-Pass-123"},
        ),
        ("patch", f"/users/{w['student'].id}", {"role": "admin"}),
        ("get", f"/users/{w['student'].id}", None),
        ("post", "/categories", {"name": "New"}),
        ("patch", f"/categories/{c}", {"name": "Renamed"}),
        ("delete", f"/categories/{c}", None),
        ("post", "/resources", {"category_id": str(c), "name": "X", "capacity": 3}),
        ("patch", f"/resources/{r}", {"capacity": 1}),
        ("put", f"/resources/{r}/managers", {"user_ids": []}),
        ("get", "/bookings/export.csv", None),
        ("get", "/audit-logs", None),
        ("put", "/policies", {"buffer_minutes": 5}),
    ]


def call(client, method, path, body, headers):
    kwargs = {"headers": headers}
    if body is not None:
        kwargs["json"] = body
    return client.request(method.upper(), f"{API}{path}", **kwargs)


# ---------- privilege escalation ----------


def test_student_is_refused_every_staff_and_admin_endpoint(client, world):
    headers = token_headers(world["student"])
    for method, path, body in staff_and_admin_calls(world) + admin_only_calls(world):
        response = call(client, method, path, body, headers)
        assert response.status_code == 403, f"{method.upper()} {path} -> {response.status_code}"


def test_manager_is_refused_every_admin_endpoint(client, world):
    headers = token_headers(world["manager"])
    for method, path, body in admin_only_calls(world):
        response = call(client, method, path, body, headers)
        assert response.status_code == 403, f"{method.upper()} {path} -> {response.status_code}"


def test_manager_cannot_act_on_resources_they_do_not_manage(client, world, db):
    other = make_resource(db, world["home"], name="Not Mine")
    headers = token_headers(world["manager"])
    slot = {"start_at": at(12).isoformat(), "end_at": at(13).isoformat()}
    assert (
        client.put(
            f"{API}/resources/{other.id}/schedule", headers=headers, json={"days": []}
        ).status_code
        == 403
    )
    assert (
        client.post(f"{API}/resources/{other.id}/blocks", headers=headers, json=slot).status_code
        == 403
    )
    theirs = make_booking(db, world["home"], other, world["other_student"], at(9), at(10))
    assert client.post(f"{API}/bookings/{theirs.id}/cancel", headers=headers).status_code == 404
    assert client.post(f"{API}/bookings/{theirs.id}/checkin", headers=headers).status_code == 404


# ---------- tenant isolation ----------


def test_admin_of_another_university_sees_nothing(client, world):
    """Every id from university A, used by university B's admin, gives 404."""
    headers = token_headers(world["away_admin"])
    r, b, c = world["resource"].id, world["booking"].id, world["category_id"]
    probes = [
        ("get", f"/resources/{r}", None),
        ("patch", f"/resources/{r}", {"capacity": 1}),
        ("get", f"/resources/{r}/availability?date={DAY}", None),
        ("get", f"/resources/{r}/schedule", None),
        ("put", f"/resources/{r}/schedule", {"days": []}),
        ("get", f"/resources/{r}/blocks", None),
        (
            "post",
            f"/resources/{r}/blocks",
            {"start_at": at(12).isoformat(), "end_at": at(13).isoformat()},
        ),
        ("delete", f"/resources/{r}/blocks/{world['block'].id}", None),
        ("put", f"/resources/{r}/managers", {"user_ids": []}),
        ("patch", f"/categories/{c}", {"name": "Stolen"}),
        ("delete", f"/categories/{c}", None),
        ("get", f"/bookings/{b}", None),
        ("post", f"/bookings/{b}/cancel", {}),
        ("post", f"/bookings/{b}/approve", {}),
        ("post", f"/bookings/{b}/checkin", None),
        ("get", f"/bookings/{b}/qr", None),
        ("get", f"/users/{world['student'].id}", None),
        ("patch", f"/users/{world['student'].id}", {"is_active": False}),
        ("post", f"/waitlist/{world['entry'].id}/decline", None),
        ("post", f"/notifications/{world['note'].id}/read", None),
        (
            "post",
            "/bookings",
            {
                "resource_id": str(r),
                "start_at": at(12).isoformat(),
                "end_at": at(13).isoformat(),
                "purpose": "Sneaky booking",
            },
        ),
        ("post", "/checkin/verify", {"token": world["booking"].checkin_token}),
    ]
    for method, path, body in probes:
        response = call(client, method, path, body, headers)
        assert response.status_code == 404, f"{method.upper()} {path} -> {response.status_code}"

    for path in ("/resources", "/bookings", "/users", "/audit-logs", "/checkins", "/waitlist"):
        data = client.get(f"{API}{path}", headers=headers).json()
        items = data["items"] if isinstance(data, dict) else data
        # Only the away admin themself may appear (in /users).
        assert all(i.get("id") == str(world["away_admin"].id) for i in items), path
    stats = client.get(f"{API}/analytics/dashboard", headers=headers).json()
    assert stats["total_bookings"] == 0 and stats["total_resources"] == 0


# ---------- other people's data ----------


def test_other_users_booking_waitlist_and_notifications_are_hidden(client, world):
    headers = token_headers(world["other_student"])
    b = world["booking"].id
    assert client.get(f"{API}/bookings/{b}", headers=headers).status_code == 404
    assert client.post(f"{API}/bookings/{b}/cancel", headers=headers).status_code == 404
    assert client.get(f"{API}/bookings/{b}/qr", headers=headers).status_code == 404
    assert (
        client.post(f"{API}/waitlist/{world['entry'].id}/accept", headers=headers).status_code
        == 404
    )
    assert client.delete(f"{API}/waitlist/{world['entry'].id}", headers=headers).status_code == 404
    assert (
        client.post(f"{API}/notifications/{world['note'].id}/read", headers=headers).status_code
        == 404
    )
    assert client.get(f"{API}/notifications", headers=headers).json()["total"] == 0
    assert client.get(f"{API}/bookings/me", headers=headers).json()["total"] == 0


# ---------- hostile input ----------


GARBAGE_BOOKINGS = [
    {"resource_id": "not-a-uuid", "start_at": "x", "end_at": "y", "purpose": "abc"},
    {"resource_id": str(uuid.uuid4()), "start_at": 5, "end_at": [], "purpose": None},
    {"purpose": "a" * 10_000},
    {"purpose": "abc\x00def"},
    {"attendees": -5},
    {"attendees": "many"},
    {"extra_field": "nope"},
    [],
    "just a string",
]


@pytest.mark.parametrize("payload", GARBAGE_BOOKINGS, ids=range(len(GARBAGE_BOOKINGS)))
def test_garbage_booking_input_is_rejected_cleanly(client, world, payload):
    body = payload
    if isinstance(payload, dict) and "resource_id" not in payload:
        body = {
            "resource_id": str(world["resource"].id),
            "start_at": at(12).isoformat(),
            "end_at": at(13).isoformat(),
            "purpose": "Normal purpose",
            **payload,
        }
    response = client.post(f"{API}/bookings", headers=token_headers(world["student"]), json=body)
    assert response.status_code == 422, response.text
    assert response.json()["error"]["code"] == "validation_error"


@pytest.mark.parametrize(
    "path",
    [
        "/resources/not-a-uuid",
        "/bookings/123",
        "/resources?min_capacity=-1",
        "/resources?limit=100000",
        "/bookings/me?scope=everything",
        "/analytics/dashboard?from=yesterday",
    ],
)
def test_bad_path_and_query_values_give_422(client, world, path):
    headers = token_headers(world["admin"])
    assert client.get(f"{API}{path}", headers=headers).status_code == 422


def test_nul_bytes_in_urls_and_bodies_are_refused(client, world):
    headers = token_headers(world["admin"])
    assert client.get(f"{API}/resources?q=abc%00def", headers=headers).status_code == 400
    response = client.patch(f"{API}/users/me", headers=headers, json={"full_name": "Bad\u0000Name"})
    assert response.status_code == 422


def test_injection_strings_are_just_text(client, world):
    headers = token_headers(world["admin"])
    for q in ["' OR 1=1 --", "%' OR '1'='1", '"; DROP TABLE bookings; --', "_%_"]:
        response = client.get(f"{API}/resources", headers=headers, params={"q": q})
        assert response.status_code == 200 and response.json()["total"] == 0, q
        assert client.get(f"{API}/users", headers=headers, params={"q": q}).status_code == 200
    login = client.post(
        f"{API}/auth/login",
        json={"tenant_slug": "home-sec", "email": "x' OR '1'='1@x.com", "password": "anything"},
    )
    assert login.status_code in (401, 422)
    # The table still exists and still has its row.
    assert client.get(f"{API}/bookings", headers=headers).json()["total"] == 1


def test_script_tags_are_stored_and_returned_as_plain_json_text(client, world):
    headers = token_headers(world["admin"])
    evil = "<script>alert('x')</script>"
    created = client.post(
        f"{API}/categories",
        headers=headers,
        json={"name": evil, "description": "<img src=x onerror=alert(1)>"},
    )
    assert created.status_code == 201
    assert created.headers["content-type"].startswith("application/json")
    assert created.json()["name"] == evil  # stored as data; React escapes it when shown
    assert created.headers["content-security-policy"].startswith("default-src 'none'")
    assert created.headers["x-content-type-options"] == "nosniff"


def test_oversized_request_body_is_refused(client, world):
    big = {"full_name": "x" * (get_settings().max_request_body_bytes + 10)}
    response = client.patch(f"{API}/users/me", headers=token_headers(world["student"]), json=big)
    assert response.status_code == 413


def test_docs_page_is_not_given_the_strict_api_csp(client):
    response = client.get("/docs")
    assert response.status_code == 200
    assert "content-security-policy" not in response.headers


# ---------- abuse limits ----------


def test_booking_creation_is_rate_limited(client, world, monkeypatch):
    import app.core.rate_limit as rate_limit

    monkeypatch.setattr(get_settings(), "booking_rate_limit", 3)
    monkeypatch.setattr(rate_limit, "_now", lambda: 1_800_000_000.0)
    headers = token_headers(world["student"])
    codes = []
    for hour in (8, 12, 13, 14):
        response = client.post(
            f"{API}/bookings",
            headers=headers,
            json={
                "resource_id": str(world["resource"].id),
                "start_at": at(hour).isoformat(),
                "end_at": at(hour + 1).isoformat(),
                "purpose": "Flood test",
            },
        )
        codes.append(response.status_code)
    assert codes[:3] == [201, 201, 201]
    assert codes[3] == 429


# ---------- transport and cookies ----------


def test_cors_allows_only_the_configured_origin(client):
    allowed = client.options(
        f"{API}/health",
        headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "GET"},
    )
    assert allowed.headers.get("access-control-allow-origin") == "http://localhost:5173"
    evil = client.options(
        f"{API}/health",
        headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"},
    )
    assert "access-control-allow-origin" not in evil.headers


def test_cookies_are_secure_when_configured(client, world, monkeypatch):
    from tests.factories import login

    monkeypatch.setattr(get_settings(), "cookie_secure", True)
    response = login(client, world["home"], world["student"])
    cookies = response.headers.get_list("set-cookie")
    assert all("Secure" in c for c in cookies)
    assert any(c.startswith("refresh_token=") and "HttpOnly" in c for c in cookies)


def test_passwords_and_hashes_never_appear_in_responses(client, world):
    headers = token_headers(world["admin"])
    for path in ("/users", f"/users/{world['student'].id}", "/auth/me", "/audit-logs"):
        text = client.get(f"{API}{path}", headers=headers).text
        assert "password_hash" not in text and "$argon2" not in text, path
