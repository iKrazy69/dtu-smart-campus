"""Phase 5: availability and the booking engine."""

import csv
import io
import threading
import uuid
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.errors import Conflict
from app.db.session import SessionLocal
from app.main import app
from app.models import (
    AvailabilitySchedule,
    BlockedSlot,
    Booking,
    BookingPolicy,
    Notification,
    User,
    WaitlistEntry,
)
from app.services.bookings import create_booking
from tests.factories import (
    assign_manager,
    auth_headers,
    make_resource,
    make_tenant,
    make_user,
    token_headers,
)

API = "/api/v1"
TZ = ZoneInfo("Asia/Kolkata")
DAY = date.today() + timedelta(days=2)


def at(hour: int, minute: int = 0, day: date = DAY) -> datetime:
    """Local time in the tenant's zone (Asia/Kolkata) on `day`."""
    return datetime.combine(day, time(hour, minute), tzinfo=TZ)


def body(resource, start, end, **extra):
    data = {
        "resource_id": str(resource.id),
        "start_at": start.isoformat(),
        "end_at": end.isoformat(),
        "purpose": "Club meeting",
    }
    data.update(extra)
    return data


@pytest.fixture
def env(db, client):
    tenant = make_tenant(db, "book-uni")
    resource = make_resource(db, tenant, name="Seminar Hall")
    admin = make_user(db, tenant, role="admin")
    manager = make_user(db, tenant, role="manager")
    other_manager = make_user(db, tenant, role="manager")
    alice = make_user(db, tenant)
    bob = make_user(db, tenant)
    assign_manager(db, resource, manager)
    return {
        "db": db,
        "tenant": tenant,
        "resource": resource,
        "admin": admin,
        "manager": manager,
        "alice": alice,
        "bob": bob,
        "h_admin": auth_headers(client, tenant, admin),
        "h_manager": auth_headers(client, tenant, manager),
        "h_other_manager": auth_headers(client, tenant, other_manager),
        "h_alice": auth_headers(client, tenant, alice),
        "h_bob": auth_headers(client, tenant, bob),
    }


def book(client, headers, resource, start, end, **extra):
    return client.post(f"{API}/bookings", headers=headers, json=body(resource, start, end, **extra))


def set_policy(db, tenant, **values):
    policy = db.get(BookingPolicy, tenant.id)
    for key, value in values.items():
        setattr(policy, key, value)
    db.commit()


# ---------- availability ----------


def test_availability_shows_slot_states(client, env):
    r = env["resource"]
    assert book(client, env["h_alice"], r, at(10), at(11)).status_code == 201
    env["db"].add(
        BlockedSlot(
            tenant_id=env["tenant"].id,
            resource_id=r.id,
            start_at=at(14).astimezone(UTC),
            end_at=at(15).astimezone(UTC),
            kind="maintenance",
        )
    )
    env["db"].commit()

    def states(headers):
        response = client.get(
            f"{API}/resources/{r.id}/availability", headers=headers, params={"date": str(DAY)}
        )
        assert response.status_code == 200, response.text
        data = response.json()
        assert data["timezone"] == "Asia/Kolkata" and data["slot_minutes"] == 30
        return {
            datetime.fromisoformat(s["start_at"]).astimezone(TZ).strftime("%H:%M"): s["status"]
            for s in data["slots"]
        }

    bob_view = states(env["h_bob"])
    assert len(bob_view) == 24  # 08:00-20:00 in 30-minute slots
    assert bob_view["10:00"] == bob_view["10:30"] == "booked"
    assert bob_view["14:00"] == "blocked"
    assert bob_view["09:30"] == bob_view["11:00"] == "available"
    assert states(env["h_alice"])["10:00"] == "mine"


def test_availability_closed_day_and_past_day(client, env):
    r = env["resource"]
    env["db"].add(
        AvailabilitySchedule(
            resource_id=r.id, tenant_id=env["tenant"].id, weekday=DAY.weekday(), is_closed=True
        )
    )
    env["db"].commit()
    closed = client.get(
        f"{API}/resources/{r.id}/availability", headers=env["h_bob"], params={"date": str(DAY)}
    ).json()
    assert closed["closed"] is True and closed["slots"] == []

    past_day = date.today() - timedelta(days=3)
    past = client.get(
        f"{API}/resources/{r.id}/availability", headers=env["h_bob"], params={"date": str(past_day)}
    ).json()
    assert {s["status"] for s in past["slots"]} == {"past"}


# ---------- creating ----------


def test_successful_booking(client, env):
    response = book(client, env["h_alice"], env["resource"], at(9), at(10, 30), attendees=20)
    assert response.status_code == 201, response.text
    data = response.json()
    assert data["status"] == "confirmed"
    assert data["has_qr"] is True and data["can_cancel"] is True
    assert data["resource"]["name"] == "Seminar Hall"
    assert "checkin_token" not in data
    note = env["db"].scalars(select(Notification).where(Notification.user_id == env["alice"].id))
    assert [n.type for n in note] == ["booking_confirmed"]


@pytest.mark.parametrize(
    ("start", "end", "extra", "fragment"),
    [
        (lambda: datetime.now(UTC) - timedelta(hours=1), lambda: datetime.now(UTC), {}, "future"),
        (
            lambda: at(9, day=date.today() + timedelta(days=40)),
            lambda: at(10, day=date.today() + timedelta(days=40)),
            {},
            "in advance",
        ),
        (lambda: at(9), lambda: at(9, 15), {}, "at least"),
        (lambda: at(9), lambda: at(14), {}, "at most"),
        (lambda: at(9, 10), lambda: at(10, 10), {}, "boundary"),
        (lambda: at(7), lambda: at(8), {}, "opening hours"),
        (lambda: at(19), lambda: at(21), {}, "opening hours"),
        (lambda: at(9), lambda: at(10), {"attendees": 31}, "holds at most"),
    ],
    ids=[
        "past",
        "too-far",
        "too-short",
        "too-long",
        "misaligned",
        "before-open",
        "after-close",
        "over-capacity",
    ],
)
def test_booking_rules(client, env, start, end, extra, fragment):
    response = book(client, env["h_alice"], env["resource"], start(), end(), **extra)
    assert response.status_code == 422, response.text
    assert fragment in response.json()["error"]["message"]


def test_booking_input_validation(client, env):
    r = env["resource"]
    naive = body(r, at(9), at(10))
    naive["start_at"] = "2030-01-01T09:00:00"
    assert client.post(f"{API}/bookings", headers=env["h_alice"], json=naive).status_code == 422
    backwards = book(client, env["h_alice"], r, at(11), at(10))
    assert backwards.status_code == 422
    short_purpose = book(client, env["h_alice"], r, at(9), at(10), purpose="x")
    assert short_purpose.status_code == 422
    unknown = body(r, at(9), at(10))
    unknown["resource_id"] = str(uuid.uuid4())
    assert client.post(f"{API}/bookings", headers=env["h_alice"], json=unknown).status_code == 404


def test_closed_day_is_rejected(client, env):
    env["db"].add(
        AvailabilitySchedule(
            resource_id=env["resource"].id,
            tenant_id=env["tenant"].id,
            weekday=DAY.weekday(),
            is_closed=True,
        )
    )
    env["db"].commit()
    response = book(client, env["h_alice"], env["resource"], at(9), at(10))
    assert response.status_code == 422 and "closed" in response.json()["error"]["message"]


def test_overlap_is_a_conflict_but_back_to_back_is_fine(client, env):
    r = env["resource"]
    assert book(client, env["h_alice"], r, at(10), at(11)).status_code == 201
    clash = book(client, env["h_bob"], r, at(10, 30), at(11, 30))
    assert clash.status_code == 409
    assert book(client, env["h_bob"], r, at(11), at(12)).status_code == 201
    assert book(client, env["h_bob"], r, at(9), at(10)).status_code == 201


def test_buffer_time_is_enforced(client, env):
    r = env["resource"]
    r.buffer_minutes = 30
    env["db"].commit()
    assert book(client, env["h_alice"], r, at(10), at(11)).status_code == 201
    assert book(client, env["h_bob"], r, at(11), at(12)).status_code == 409
    assert book(client, env["h_bob"], r, at(11, 30), at(12, 30)).status_code == 201
    # The buffer also protects the gap BEFORE an existing booking.
    assert book(client, env["h_bob"], r, at(9), at(10)).status_code == 409


def test_blocked_period_and_maintenance_status(client, env):
    db, r = env["db"], env["resource"]
    db.add(
        BlockedSlot(
            tenant_id=env["tenant"].id,
            resource_id=r.id,
            start_at=at(13).astimezone(UTC),
            end_at=at(15).astimezone(UTC),
        )
    )
    db.commit()
    assert book(client, env["h_alice"], r, at(14), at(15)).status_code == 409

    r.status = "maintenance"
    db.commit()
    assert book(client, env["h_alice"], r, at(9), at(10)).status_code == 409
    r.status = "inactive"
    db.commit()
    assert book(client, env["h_alice"], r, at(9), at(10)).status_code == 404


def test_waitlist_offer_holds_the_slot_for_its_owner(client, env):
    db, r = env["db"], env["resource"]
    db.add(
        WaitlistEntry(
            tenant_id=env["tenant"].id,
            resource_id=r.id,
            user_id=env["bob"].id,
            start_at=at(16).astimezone(UTC),
            end_at=at(17).astimezone(UTC),
            purpose="Waiting",
            status="offered",
            offered_at=datetime.now(UTC),
            offer_expires_at=datetime.now(UTC) + timedelta(minutes=30),
        )
    )
    db.commit()
    assert book(client, env["h_alice"], r, at(16), at(17)).status_code == 409


def test_active_booking_limit(client, env):
    set_policy(env["db"], env["tenant"], max_active_bookings_per_user=2)
    r = env["resource"]
    assert book(client, env["h_alice"], r, at(8), at(9)).status_code == 201
    assert book(client, env["h_alice"], r, at(10), at(11)).status_code == 201
    third = book(client, env["h_alice"], r, at(12), at(13))
    assert third.status_code == 409 and "limit 2" in third.json()["error"]["message"]
    # Admins are not limited.
    for hour in (14, 15, 16):
        assert book(client, env["h_admin"], r, at(hour), at(hour + 1)).status_code == 201


# ---------- approval flow ----------


def test_approval_flow(client, env):
    db, r = env["db"], env["resource"]
    r.requires_approval = True
    db.commit()

    pending = book(client, env["h_alice"], r, at(10), at(11))
    assert pending.status_code == 201 and pending.json()["status"] == "pending"
    assert pending.json()["has_qr"] is False
    booking_id = pending.json()["id"]

    # A pending request already holds the slot.
    assert book(client, env["h_bob"], r, at(10), at(11)).status_code == 409
    types = db.scalars(select(Notification.type).where(Notification.user_id == env["manager"].id))
    assert list(types) == ["approval_needed"]

    url = f"{API}/bookings/{booking_id}"
    assert client.post(f"{url}/approve", headers=env["h_alice"]).status_code == 403
    assert client.post(f"{url}/approve", headers=env["h_other_manager"]).status_code == 404

    queue = client.get(f"{API}/bookings", headers=env["h_manager"], params={"status": "pending"})
    assert [b["id"] for b in queue.json()["items"]] == [booking_id]
    assert queue.json()["items"][0]["can_review"] is True

    approved = client.post(f"{url}/approve", headers=env["h_manager"], json={"note": "Enjoy"})
    assert approved.status_code == 200 and approved.json()["status"] == "confirmed"
    assert client.post(f"{url}/approve", headers=env["h_manager"]).status_code == 409
    db.expire_all()
    assert db.get(Booking, uuid.UUID(booking_id)).checkin_token


def test_manager_and_admin_bookings_skip_approval(client, env):
    env["resource"].requires_approval = True
    env["db"].commit()
    assert book(client, env["h_manager"], env["resource"], at(9), at(10)).json()["status"] == (
        "confirmed"
    )


def test_rejection_frees_the_slot(client, env):
    db, r = env["db"], env["resource"]
    r.requires_approval = True
    db.commit()
    booking_id = book(client, env["h_alice"], r, at(10), at(11)).json()["id"]
    rejected = client.post(
        f"{API}/bookings/{booking_id}/reject", headers=env["h_manager"], json={"note": "Exams"}
    )
    assert rejected.status_code == 200 and rejected.json()["status"] == "rejected"
    assert rejected.json()["decision_note"] == "Exams"
    assert book(client, env["h_bob"], r, at(10), at(11)).status_code == 201


# ---------- cancelling ----------


def test_owner_cancels_and_slot_is_freed(client, env):
    r = env["resource"]
    booking_id = book(client, env["h_alice"], r, at(10), at(11)).json()["id"]
    assert (
        client.post(f"{API}/bookings/{booking_id}/cancel", headers=env["h_bob"]).status_code == 404
    )
    cancelled = client.post(
        f"{API}/bookings/{booking_id}/cancel",
        headers=env["h_alice"],
        json={"reason": "Plans changed"},
    )
    assert cancelled.status_code == 200 and cancelled.json()["status"] == "cancelled"
    assert book(client, env["h_bob"], r, at(10), at(11)).status_code == 201
    again = client.post(f"{API}/bookings/{booking_id}/cancel", headers=env["h_alice"])
    assert again.status_code == 409


def test_cancellation_deadline_applies_to_owners_not_managers(client, env):
    set_policy(env["db"], env["tenant"], cancellation_deadline_hours=168)
    booking = book(client, env["h_alice"], env["resource"], at(10), at(11)).json()
    assert booking["can_cancel"] is False
    url = f"{API}/bookings/{booking['id']}/cancel"
    late = client.post(url, headers=env["h_alice"])
    assert late.status_code == 409 and "168 hours" in late.json()["error"]["message"]
    by_manager = client.post(url, headers=env["h_manager"], json={"reason": "Event"})
    assert by_manager.status_code == 200
    notes = env["db"].scalars(
        select(Notification.type).where(Notification.user_id == env["alice"].id)
    )
    assert "booking_cancelled" in list(notes)


# ---------- visibility ----------


def test_booking_visibility(client, env, db):
    r = env["resource"]
    booking_id = book(client, env["h_alice"], r, at(10), at(11)).json()["id"]
    url = f"{API}/bookings/{booking_id}"
    assert client.get(url, headers=env["h_alice"]).status_code == 200
    assert client.get(url, headers=env["h_bob"]).status_code == 404
    assert client.get(url, headers=env["h_manager"]).status_code == 200
    assert client.get(url, headers=env["h_other_manager"]).status_code == 404
    assert client.get(url, headers=env["h_admin"]).status_code == 200

    other_tenant = make_tenant(db, "elsewhere")
    stranger = make_user(db, other_tenant, role="admin")
    assert client.get(url, headers=auth_headers(client, other_tenant, stranger)).status_code == 404

    assert client.get(f"{API}/bookings", headers=env["h_alice"]).status_code == 403
    assert client.get(f"{API}/bookings", headers=env["h_other_manager"]).json()["total"] == 0
    assert client.get(f"{API}/bookings", headers=env["h_manager"]).json()["total"] == 1


def test_my_bookings_scopes(client, env):
    r = env["resource"]
    first = book(client, env["h_alice"], r, at(10), at(11)).json()["id"]
    second = book(client, env["h_alice"], r, at(12), at(13)).json()["id"]
    client.post(f"{API}/bookings/{second}/cancel", headers=env["h_alice"])
    upcoming = client.get(f"{API}/bookings/me", headers=env["h_alice"]).json()
    assert [b["id"] for b in upcoming["items"]] == [first]
    past = client.get(f"{API}/bookings/me", headers=env["h_alice"], params={"scope": "past"}).json()
    assert [b["id"] for b in past["items"]] == [second]


# ---------- export ----------


def test_csv_export_is_admin_only_and_escapes_formulas(client, env):
    r = env["resource"]
    book(client, env["h_alice"], r, at(10), at(11), purpose='=HYPERLINK("http://evil")')
    response = client.get(f"{API}/bookings/export.csv", headers=env["h_admin"])
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    rows = list(csv.reader(io.StringIO(response.text)))
    assert rows[0][0] == "booking_id" and len(rows) == 2
    assert rows[1][7].startswith("'=")
    assert client.get(f"{API}/bookings/export.csv", headers=env["h_manager"]).status_code == 403


# ---------- concurrency ----------


def test_simultaneous_bookings_through_the_service(env):
    """Ten users try to book the same slot at the same instant: exactly one wins."""
    db, tenant, r = env["db"], env["tenant"], env["resource"]
    user_ids = [make_user(db, tenant).id for _ in range(10)]
    barrier = threading.Barrier(len(user_ids))
    outcomes: list[str] = []
    lock = threading.Lock()

    def attempt(user_id):
        with SessionLocal() as session:
            user = session.get(User, user_id)
            barrier.wait()
            try:
                create_booking(
                    session,
                    user=user,
                    resource_id=r.id,
                    start_at=at(15),
                    end_at=at(16),
                    purpose="Race",
                    attendees=None,
                    ip=None,
                )
                result = "created"
            except Conflict:
                result = "conflict"
        with lock:
            outcomes.append(result)

    threads = [threading.Thread(target=attempt, args=(uid,)) for uid in user_ids]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(outcomes) == ["conflict"] * 9 + ["created"]
    db.expire_all()
    stored = db.scalars(select(Booking).where(Booking.resource_id == r.id)).all()
    assert len(stored) == 1


def test_simultaneous_bookings_through_the_api(env):
    """Same race, but as real HTTP requests through the whole app."""
    db, tenant, r = env["db"], env["tenant"], env["resource"]
    users = [make_user(db, tenant) for _ in range(8)]
    clients = []
    for user in users:
        c = TestClient(app)
        clients.append((c, token_headers(user)))
    barrier = threading.Barrier(len(clients))
    codes: list[int] = []
    lock = threading.Lock()

    def attempt(c, headers):
        barrier.wait()
        response = book(c, headers, r, at(17), at(18))
        with lock:
            codes.append(response.status_code)

    threads = [threading.Thread(target=attempt, args=pair) for pair in clients]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(codes) == [201] + [409] * (len(clients) - 1)
