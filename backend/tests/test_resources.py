"""Phase 4: categories, resources, managers, schedules, blocks and policies."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app.models import Booking, BookingPolicy, Notification, Resource
from app.services.policies import effective_policy
from tests.factories import (
    assign_manager,
    auth_headers,
    make_booking,
    make_tenant,
    make_user,
)

API = "/api/v1"


@pytest.fixture
def env(db, client):
    home = make_tenant(db, "home")
    away = make_tenant(db, "away")
    admin = make_user(db, home, role="admin")
    manager = make_user(db, home, role="manager")
    other_manager = make_user(db, home, role="manager")
    student = make_user(db, home, role="student")
    away_admin = make_user(db, away, role="admin")
    return {
        "db": db,
        "home": home,
        "away": away,
        "admin": admin,
        "manager": manager,
        "other_manager": other_manager,
        "student": student,
        "away_admin": away_admin,
        "h_admin": auth_headers(client, home, admin),
        "h_manager": auth_headers(client, home, manager),
        "h_other_manager": auth_headers(client, home, other_manager),
        "h_student": auth_headers(client, home, student),
        "h_away": auth_headers(client, away, away_admin),
    }


def create_category(client, headers, name="Seminar hall"):
    response = client.post(f"{API}/categories", headers=headers, json={"name": name})
    assert response.status_code == 201, response.text
    return response.json()


def create_resource(client, headers, category_id, **overrides):
    body = {
        "category_id": category_id,
        "name": "Seminar Hall 2",
        "capacity": 80,
        "building": "Admin Block",
        "facilities": ["Projector", "AC"],
        "opening_time": "08:00",
        "closing_time": "20:00",
    }
    body.update(overrides)
    response = client.post(f"{API}/resources", headers=headers, json=body)
    assert response.status_code == 201, response.text
    return response.json()


# ---------- effective policy (pure function) ----------


def test_effective_policy_uses_resource_overrides():
    policy = BookingPolicy(
        max_duration_minutes=240,
        min_duration_minutes=30,
        advance_booking_days=30,
        cancellation_deadline_hours=2,
        buffer_minutes=0,
        slot_minutes=30,
        max_active_bookings_per_user=5,
        waitlist_offer_minutes=30,
        checkin_grace_minutes=15,
        checkin_opens_minutes_before=15,
        reminder_minutes_before=60,
    )
    plain = Resource(requires_approval=False)
    assert effective_policy(policy, plain).max_duration_minutes == 240
    assert effective_policy(policy, plain).buffer_minutes == 0

    special = Resource(
        requires_approval=True,
        max_duration_minutes=20,
        buffer_minutes=10,
        advance_booking_days=7,
        cancellation_deadline_hours=0,
    )
    eff = effective_policy(policy, special)
    assert eff.max_duration_minutes == 20
    assert eff.min_duration_minutes == 20  # never larger than max
    assert eff.buffer_minutes == 10
    assert eff.advance_booking_days == 7
    assert eff.cancellation_deadline_hours == 0
    assert eff.requires_approval is True


# ---------- categories ----------


def test_admin_manages_categories(client, env):
    cat = create_category(client, env["h_admin"])
    listed = client.get(f"{API}/categories", headers=env["h_student"]).json()
    assert [c["name"] for c in listed] == ["Seminar hall"]
    dup = client.post(f"{API}/categories", headers=env["h_admin"], json={"name": "Seminar hall"})
    assert dup.status_code == 409
    renamed = client.patch(
        f"{API}/categories/{cat['id']}", headers=env["h_admin"], json={"name": "Halls"}
    )
    assert renamed.json()["name"] == "Halls"
    assert client.delete(f"{API}/categories/{cat['id']}", headers=env["h_admin"]).status_code == 204


@pytest.mark.parametrize("who", ["h_student", "h_manager"])
def test_non_admins_cannot_write_categories(client, env, who):
    assert client.post(f"{API}/categories", headers=env[who], json={"name": "X"}).status_code == 403


def test_category_in_use_cannot_be_deleted(client, env):
    cat = create_category(client, env["h_admin"])
    create_resource(client, env["h_admin"], cat["id"])
    response = client.delete(f"{API}/categories/{cat['id']}", headers=env["h_admin"])
    assert response.status_code == 409


def test_categories_are_tenant_scoped(client, env):
    cat = create_category(client, env["h_admin"])
    assert client.get(f"{API}/categories", headers=env["h_away"]).json() == []
    patch = client.patch(f"{API}/categories/{cat['id']}", headers=env["h_away"], json={"name": "Y"})
    assert patch.status_code == 404


# ---------- resources ----------


def test_admin_creates_and_updates_a_resource(client, env):
    cat = create_category(client, env["h_admin"])
    res = create_resource(client, env["h_admin"], cat["id"])
    assert res["category"]["name"] == "Seminar hall"
    assert res["facilities"] == ["Projector", "AC"]
    assert res["can_manage"] is True

    updated = client.patch(
        f"{API}/resources/{res['id']}",
        headers=env["h_admin"],
        json={"capacity": 100, "requires_approval": True},
    )
    assert updated.status_code == 200
    assert updated.json()["capacity"] == 100 and updated.json()["requires_approval"] is True


def test_resource_validation(client, env):
    cat = create_category(client, env["h_admin"])
    bad_hours = {
        "category_id": cat["id"],
        "name": "X",
        "capacity": 10,
        "opening_time": "18:00",
        "closing_time": "09:00",
    }
    assert (
        client.post(f"{API}/resources", headers=env["h_admin"], json=bad_hours).status_code == 422
    )
    zero = {"category_id": cat["id"], "name": "X", "capacity": 0}
    assert client.post(f"{API}/resources", headers=env["h_admin"], json=zero).status_code == 422
    patch = client.patch(
        f"{API}/resources/{create_resource(client, env['h_admin'], cat['id'])['id']}",
        headers=env["h_admin"],
        json={"closing_time": "07:00"},
    )
    assert patch.status_code == 400


def test_duplicate_resource_name_conflicts(client, env):
    cat = create_category(client, env["h_admin"])
    create_resource(client, env["h_admin"], cat["id"])
    again = client.post(
        f"{API}/resources",
        headers=env["h_admin"],
        json={"category_id": cat["id"], "name": "Seminar Hall 2", "capacity": 5},
    )
    assert again.status_code == 409


@pytest.mark.parametrize("who", ["h_student", "h_manager"])
def test_only_admins_create_resources(client, env, who):
    cat = create_category(client, env["h_admin"])
    body = {"category_id": cat["id"], "name": "Lab 1", "capacity": 20}
    assert client.post(f"{API}/resources", headers=env[who], json=body).status_code == 403


def test_list_filters_and_hides_inactive_from_students(client, env):
    halls = create_category(client, env["h_admin"], "Halls")
    labs = create_category(client, env["h_admin"], "Labs")
    create_resource(client, env["h_admin"], halls["id"], name="Big Hall", capacity=200)
    create_resource(client, env["h_admin"], labs["id"], name="Physics Lab", capacity=30)
    create_resource(
        client, env["h_admin"], labs["id"], name="Old Lab", capacity=30, status="inactive"
    )

    def names(headers, **params):
        response = client.get(f"{API}/resources", headers=headers, params=params)
        assert response.status_code == 200
        return sorted(r["name"] for r in response.json()["items"])

    assert names(env["h_student"]) == ["Big Hall", "Physics Lab"]
    assert names(env["h_admin"]) == ["Big Hall", "Old Lab", "Physics Lab"]
    assert names(env["h_student"], category_id=labs["id"]) == ["Physics Lab"]
    assert names(env["h_student"], min_capacity=100) == ["Big Hall"]
    assert names(env["h_student"], q="physics") == ["Physics Lab"]
    old = client.get(f"{API}/resources", headers=env["h_admin"], params={"q": "old"}).json()
    old_id = old["items"][0]["id"]
    assert client.get(f"{API}/resources/{old_id}", headers=env["h_student"]).status_code == 404


def test_resources_are_tenant_scoped(client, env):
    cat = create_category(client, env["h_admin"])
    res = create_resource(client, env["h_admin"], cat["id"])
    assert client.get(f"{API}/resources/{res['id']}", headers=env["h_away"]).status_code == 404
    assert client.get(f"{API}/resources", headers=env["h_away"]).json()["total"] == 0
    patch = client.patch(
        f"{API}/resources/{res['id']}", headers=env["h_away"], json={"capacity": 1}
    )
    assert patch.status_code == 404
    # A resource in another tenant cannot use this tenant's category.
    body = {"category_id": cat["id"], "name": "Sneaky", "capacity": 5}
    assert client.post(f"{API}/resources", headers=env["h_away"], json=body).status_code == 404


# ---------- managers ----------


def test_assign_managers(client, env):
    cat = create_category(client, env["h_admin"])
    res = create_resource(client, env["h_admin"], cat["id"])
    url = f"{API}/resources/{res['id']}/managers"

    ok = client.put(url, headers=env["h_admin"], json={"user_ids": [str(env["manager"].id)]})
    assert ok.status_code == 200 and ok.json()[0]["id"] == str(env["manager"].id)

    student = client.put(url, headers=env["h_admin"], json={"user_ids": [str(env["student"].id)]})
    assert student.status_code == 400
    foreign = client.put(
        url, headers=env["h_admin"], json={"user_ids": [str(env["away_admin"].id)]}
    )
    assert foreign.status_code == 404
    assert client.put(url, headers=env["h_manager"], json={"user_ids": []}).status_code == 403

    mine = client.get(f"{API}/resources", headers=env["h_manager"], params={"managed": True})
    assert [r["id"] for r in mine.json()["items"]] == [res["id"]]
    assert mine.json()["items"][0]["can_manage"] is True
    theirs = client.get(
        f"{API}/resources", headers=env["h_other_manager"], params={"managed": True}
    )
    assert theirs.json()["total"] == 0


def test_role_change_removes_manager_assignments(client, env):
    cat = create_category(client, env["h_admin"])
    res = create_resource(client, env["h_admin"], cat["id"])
    client.put(
        f"{API}/resources/{res['id']}/managers",
        headers=env["h_admin"],
        json={"user_ids": [str(env["manager"].id)]},
    )
    client.patch(
        f"{API}/users/{env['manager'].id}", headers=env["h_admin"], json={"role": "student"}
    )
    assert (
        client.get(f"{API}/resources/{res['id']}", headers=env["h_admin"]).json()["managers"] == []
    )


# ---------- schedule ----------


def test_schedule_defaults_and_custom_days(client, env):
    cat = create_category(client, env["h_admin"])
    res = create_resource(client, env["h_admin"], cat["id"])
    db = env["db"]
    assign_manager(db, db.get(Resource, res["id"]), env["manager"])
    url = f"{API}/resources/{res['id']}/schedule"

    default = client.get(url, headers=env["h_student"]).json()
    assert len(default) == 7 and all(not d["custom"] for d in default)

    body = {
        "days": [
            {"weekday": 5, "open_time": "10:00", "close_time": "14:00"},
            {"weekday": 6, "is_closed": True},
        ]
    }
    put = client.put(url, headers=env["h_manager"], json=body)
    assert put.status_code == 200, put.text
    days = {d["weekday"]: d for d in put.json()}
    assert days[5]["open_time"] == "10:00:00" and days[5]["custom"]
    assert days[6]["is_closed"] is True
    assert days[0]["custom"] is False

    assert client.put(url, headers=env["h_other_manager"], json=body).status_code == 403
    assert client.put(url, headers=env["h_student"], json=body).status_code == 403
    bad = {"days": [{"weekday": 1, "open_time": "12:00", "close_time": "11:00"}]}
    assert client.put(url, headers=env["h_manager"], json=bad).status_code == 422
    twice = {"days": [{"weekday": 1, "is_closed": True}, {"weekday": 1, "is_closed": True}]}
    assert client.put(url, headers=env["h_manager"], json=twice).status_code == 422


# ---------- blocks ----------


def _future(hours: int) -> datetime:
    base = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)
    return base + timedelta(days=2, hours=hours)


def test_block_without_conflicts(client, env):
    cat = create_category(client, env["h_admin"])
    res = create_resource(client, env["h_admin"], cat["id"])
    url = f"{API}/resources/{res['id']}/blocks"
    body = {
        "start_at": _future(0).isoformat(),
        "end_at": _future(3).isoformat(),
        "kind": "maintenance",
        "reason": "Projector repair",
    }
    created = client.post(url, headers=env["h_admin"], json=body)
    assert created.status_code == 201, created.text
    listed = client.get(url, headers=env["h_student"]).json()
    assert [b["reason"] for b in listed] == ["Projector repair"]
    deleted = client.delete(f"{url}/{created.json()['id']}", headers=env["h_admin"])
    assert deleted.status_code == 204
    assert client.get(url, headers=env["h_student"]).json() == []


def test_block_rejects_past_and_naive_times(client, env):
    cat = create_category(client, env["h_admin"])
    res = create_resource(client, env["h_admin"], cat["id"])
    url = f"{API}/resources/{res['id']}/blocks"
    past = {
        "start_at": (datetime.now(UTC) - timedelta(days=2)).isoformat(),
        "end_at": (datetime.now(UTC) - timedelta(days=1)).isoformat(),
    }
    assert client.post(url, headers=env["h_admin"], json=past).status_code == 400
    naive = {"start_at": "2030-01-01T10:00:00", "end_at": "2030-01-01T11:00:00"}
    assert client.post(url, headers=env["h_admin"], json=naive).status_code == 422


def test_block_over_bookings_needs_confirmation_then_cancels_them(client, env):
    db = env["db"]
    cat = create_category(client, env["h_admin"])
    res = create_resource(client, env["h_admin"], cat["id"])
    resource = db.get(Resource, res["id"])
    booking = make_booking(db, env["home"], resource, env["student"], _future(1), _future(2))
    url = f"{API}/resources/{res['id']}/blocks"
    body = {"start_at": _future(0).isoformat(), "end_at": _future(4).isoformat(), "reason": "Exam"}

    refused = client.post(url, headers=env["h_admin"], json=body)
    assert refused.status_code == 409
    assert refused.json()["error"]["details"][0]["booking_id"] == str(booking.id)

    forced = client.post(url, headers=env["h_admin"], json={**body, "cancel_conflicting": True})
    assert forced.status_code == 201
    db.expire_all()
    cancelled = db.get(Booking, booking.id)
    assert cancelled.status == "cancelled" and "Exam" in cancelled.cancellation_reason
    note = db.scalars(select(Notification).where(Notification.user_id == env["student"].id)).one()
    assert note.type == "booking_cancelled"


def test_only_assigned_managers_can_block(client, env):
    db = env["db"]
    cat = create_category(client, env["h_admin"])
    res = create_resource(client, env["h_admin"], cat["id"])
    assign_manager(db, db.get(Resource, res["id"]), env["manager"])
    url = f"{API}/resources/{res['id']}/blocks"
    body = {"start_at": _future(0).isoformat(), "end_at": _future(1).isoformat()}
    assert client.post(url, headers=env["h_manager"], json=body).status_code == 201
    assert client.post(url, headers=env["h_other_manager"], json=body).status_code == 403
    assert client.post(url, headers=env["h_student"], json=body).status_code == 403


# ---------- policies ----------


def test_policy_read_and_update(client, env):
    current = client.get(f"{API}/policies", headers=env["h_student"])
    assert current.status_code == 200 and current.json()["max_duration_minutes"] == 240

    update = client.put(
        f"{API}/policies", headers=env["h_admin"], json={"buffer_minutes": 10, "slot_minutes": 15}
    )
    assert update.status_code == 200
    assert update.json()["buffer_minutes"] == 10 and update.json()["slot_minutes"] == 15

    assert client.put(f"{API}/policies", headers=env["h_manager"], json={}).status_code == 403
    too_big = client.put(
        f"{API}/policies", headers=env["h_admin"], json={"min_duration_minutes": 600}
    )
    assert too_big.status_code == 400
    bad_slot = client.put(f"{API}/policies", headers=env["h_admin"], json={"slot_minutes": 7})
    assert bad_slot.status_code == 422
    away = client.get(f"{API}/policies", headers=env["h_away"]).json()
    assert away["buffer_minutes"] == 0
