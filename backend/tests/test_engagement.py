"""Phase 7: waitlist, QR check-in, notifications, background jobs, analytics, audit log."""

import threading
import uuid
from datetime import UTC, date, datetime, time, timedelta
from unittest.mock import patch
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select

from app.db.session import SessionLocal
from app.models import Booking, CheckIn, Notification, WaitlistEntry
from app.services import waitlist
from app.tasks import jobs
from app.tasks.email import deliver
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
DAY = date.today() + timedelta(days=2)


def at(hour: int, minute: int = 0, day: date = DAY) -> datetime:
    return datetime.combine(day, time(hour, minute), tzinfo=TZ)


def slot(resource, start, end, **extra):
    data = {
        "resource_id": str(resource.id),
        "start_at": start.isoformat(),
        "end_at": end.isoformat(),
        "purpose": "Study group",
    }
    data.update(extra)
    return data


@pytest.fixture
def env(db):
    tenant = make_tenant(db, "engage")
    resource = make_resource(db, tenant, name="Lab 1")
    manager = make_user(db, tenant, role="manager")
    assign_manager(db, resource, manager)
    users = {name: make_user(db, tenant) for name in ("alice", "bob", "carol")}
    return {
        "db": db,
        "tenant": tenant,
        "resource": resource,
        "manager": manager,
        "admin": make_user(db, tenant, role="admin"),
        "other_manager": make_user(db, tenant, role="manager"),
        **users,
    }


def h(user):
    return token_headers(user)


def statuses(db, *entry_ids):
    db.expire_all()
    return [db.get(WaitlistEntry, uuid.UUID(e)).status for e in entry_ids]


# ---------- waitlist ----------


def test_waitlist_full_flow(client, env):
    db, r = env["db"], env["resource"]
    free = client.post(f"{API}/waitlist", headers=h(env["bob"]), json=slot(r, at(10), at(11)))
    assert free.status_code == 409 and "free" in free.json()["error"]["message"]

    booking = client.post(f"{API}/bookings", headers=h(env["alice"]), json=slot(r, at(10), at(11)))
    assert booking.status_code == 201

    bob = client.post(f"{API}/waitlist", headers=h(env["bob"]), json=slot(r, at(10), at(11)))
    carol = client.post(f"{API}/waitlist", headers=h(env["carol"]), json=slot(r, at(10), at(11)))
    assert bob.status_code == carol.status_code == 201
    assert bob.json()["position"] == 1 and carol.json()["position"] == 2
    again = client.post(f"{API}/waitlist", headers=h(env["bob"]), json=slot(r, at(10), at(11)))
    assert again.status_code == 409

    # The slot frees up: Bob (first in line) gets the offer, Carol keeps waiting.
    client.post(f"{API}/bookings/{booking.json()['id']}/cancel", headers=h(env["alice"]))
    assert statuses(db, bob.json()["id"], carol.json()["id"]) == ["offered", "waiting"]
    offer_note = db.scalars(
        select(Notification).where(
            Notification.user_id == env["bob"].id, Notification.type == "waitlist_offer"
        )
    ).one()
    assert "Lab 1" in offer_note.title

    # While offered, nobody else can grab it.
    grab = client.post(f"{API}/bookings", headers=h(env["alice"]), json=slot(r, at(10), at(11)))
    assert grab.status_code == 409
    avail = client.get(
        f"{API}/resources/{r.id}/availability", headers=h(env["carol"]), params={"date": str(DAY)}
    ).json()
    held = {
        datetime.fromisoformat(s["start_at"]).astimezone(TZ).hour
        for s in avail["slots"]
        if s["status"] == "held"
    }
    assert held == {10}

    # Carol cannot accept Bob's offer; Bob can.
    url = f"{API}/waitlist/{bob.json()['id']}/accept"
    assert client.post(url, headers=h(env["carol"])).status_code == 404
    accepted = client.post(url, headers=h(env["bob"]))
    assert accepted.status_code == 201, accepted.text
    assert accepted.json()["status"] == "confirmed" and accepted.json()["user"]["id"] == str(
        env["bob"].id
    )
    assert statuses(db, bob.json()["id"]) == ["accepted"]
    assert client.post(url, headers=h(env["bob"])).status_code == 409


def test_declined_offer_goes_to_the_next_person(client, env):
    db, r = env["db"], env["resource"]
    booking = make_booking(db, env["tenant"], r, env["alice"], at(14), at(15))
    bob = client.post(f"{API}/waitlist", headers=h(env["bob"]), json=slot(r, at(14), at(15))).json()
    carol = client.post(
        f"{API}/waitlist", headers=h(env["carol"]), json=slot(r, at(14), at(15))
    ).json()
    client.post(f"{API}/bookings/{booking.id}/cancel", headers=h(env["alice"]))
    declined = client.post(f"{API}/waitlist/{bob['id']}/decline", headers=h(env["bob"]))
    assert declined.status_code == 200 and declined.json()["status"] == "declined"
    assert statuses(db, carol["id"]) == ["offered"]


def test_expired_offer_moves_on(client, env):
    db, r = env["db"], env["resource"]
    booking = make_booking(db, env["tenant"], r, env["alice"], at(16), at(17))
    bob = client.post(f"{API}/waitlist", headers=h(env["bob"]), json=slot(r, at(16), at(17))).json()
    carol = client.post(
        f"{API}/waitlist", headers=h(env["carol"]), json=slot(r, at(16), at(17))
    ).json()
    client.post(f"{API}/bookings/{booking.id}/cancel", headers=h(env["alice"]))
    entry = db.get(WaitlistEntry, uuid.UUID(bob["id"]))
    entry.offer_expires_at = datetime.now(UTC) - timedelta(seconds=1)
    db.commit()

    late = client.post(f"{API}/waitlist/{bob['id']}/accept", headers=h(env["bob"]))
    assert late.status_code == 409
    assert statuses(db, bob["id"], carol["id"]) == ["expired", "offered"]


def test_periodic_job_expires_offers(env):
    db, r = env["db"], env["resource"]
    booking = make_booking(db, env["tenant"], r, env["alice"], at(12), at(13))
    with SessionLocal() as s:
        waitlist.join(
            s,
            user=s.get(type(env["bob"]), env["bob"].id),
            resource_id=r.id,
            start_at=at(12),
            end_at=at(13),
            purpose="x" * 5,
            attendees=None,
            ip="",
        )
    booking.status = "cancelled"
    db.commit()
    with SessionLocal() as s:
        assert jobs.run_process_waitlists(s) == 0  # nothing stale yet
        assert waitlist.process_resource(s, env["tenant"].id, r.id) == 1
    entry = db.scalars(select(WaitlistEntry)).one()
    db.refresh(entry)
    entry.offer_expires_at = datetime.now(UTC) - timedelta(minutes=1)
    db.commit()
    with SessionLocal() as s:
        jobs.run_process_waitlists(s)
    db.refresh(entry)
    # The offer timed out and nobody else is waiting, so the entry ends as expired.
    assert entry.status == "expired"


def test_concurrent_processing_never_double_offers(env):
    db, r = env["db"], env["resource"]
    booking = make_booking(db, env["tenant"], r, env["alice"], at(9), at(10))
    for name in ("bob", "carol"):
        with SessionLocal() as s:
            waitlist.join(
                s,
                user=s.get(type(env[name]), env[name].id),
                resource_id=r.id,
                start_at=at(9),
                end_at=at(10),
                purpose="Waiting",
                attendees=None,
                ip="",
            )
    booking.status = "cancelled"
    db.commit()

    barrier = threading.Barrier(4)

    def run():
        with SessionLocal() as s:
            barrier.wait()
            waitlist.process_resource(s, env["tenant"].id, r.id)

    threads = [threading.Thread(target=run) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    db.expire_all()
    offered = db.scalars(select(WaitlistEntry).where(WaitlistEntry.status == "offered")).all()
    assert len(offered) == 1 and offered[0].user_id == env["bob"].id


def test_staff_waitlist_view(client, env):
    db, r = env["db"], env["resource"]
    make_booking(db, env["tenant"], r, env["alice"], at(11), at(12))
    client.post(f"{API}/waitlist", headers=h(env["bob"]), json=slot(r, at(11), at(12)))
    assert len(client.get(f"{API}/waitlist", headers=h(env["manager"])).json()) == 1
    assert client.get(f"{API}/waitlist", headers=h(env["other_manager"])).json() == []
    assert client.get(f"{API}/waitlist", headers=h(env["bob"])).status_code == 403
    mine = client.get(f"{API}/waitlist/me", headers=h(env["bob"])).json()
    assert mine[0]["position"] == 1
    assert (
        client.delete(f"{API}/waitlist/{mine[0]['id']}", headers=h(env["bob"])).status_code == 204
    )
    assert client.get(f"{API}/waitlist/me", headers=h(env["bob"])).json() == []


# ---------- QR check-in ----------


def _live_booking(env, user="alice", minutes_from_now=-5, length=60):
    start = datetime.now(UTC).replace(microsecond=0) + timedelta(minutes=minutes_from_now)
    return make_booking(
        env["db"],
        env["tenant"],
        env["resource"],
        env[user],
        start,
        start + timedelta(minutes=length),
    )


def test_qr_code_is_an_svg_with_only_a_link(client, env):
    booking = _live_booking(env)
    response = client.get(f"{API}/bookings/{booking.id}/qr", headers=h(env["alice"]))
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("image/svg+xml")
    assert response.headers["cache-control"] == "no-store, private"
    assert response.text.lstrip().startswith("<svg") or "<svg" in response.text[:200]
    assert env["alice"].email not in response.text
    assert client.get(f"{API}/bookings/{booking.id}/qr", headers=h(env["bob"])).status_code == 404


def test_qr_check_in_rules(client, env):
    booking = _live_booking(env)
    token = booking.checkin_token
    url = f"{API}/checkin/verify"
    assert client.post(url, headers=h(env["alice"]), json={"token": token}).status_code == 403
    assert (
        client.post(url, headers=h(env["other_manager"]), json={"token": token}).status_code == 403
    )
    bad = client.post(url, headers=h(env["manager"]), json={"token": "x" * 43})
    assert bad.status_code == 404

    ok = client.post(url, headers=h(env["manager"]), json={"token": token})
    assert ok.status_code == 200, ok.text
    assert ok.json()["method"] == "qr" and ok.json()["user"]["id"] == str(env["alice"].id)
    twice = client.post(url, headers=h(env["manager"]), json={"token": token})
    assert twice.status_code == 409 and "Already checked in" in twice.json()["error"]["message"]

    listed = client.get(f"{API}/checkins", headers=h(env["manager"])).json()
    assert [c["booking_id"] for c in listed] == [str(booking.id)]


def test_check_in_window(client, env):
    early = _live_booking(env, minutes_from_now=60)
    response = client.post(
        f"{API}/checkin/verify", headers=h(env["manager"]), json={"token": early.checkin_token}
    )
    assert response.status_code == 409 and "opens" in response.json()["error"]["message"]
    soon = _live_booking(env, user="bob", minutes_from_now=10, length=30)
    manual = client.post(f"{API}/bookings/{soon.id}/checkin", headers=h(env["manager"]))
    assert manual.status_code == 200 and manual.json()["method"] == "manual"


def test_check_in_is_tenant_scoped(client, env, db):
    booking = _live_booking(env)
    other = make_tenant(db, "rival")
    rival_admin = make_user(db, other, role="admin")
    response = client.post(
        f"{API}/checkin/verify", headers=h(rival_admin), json={"token": booking.checkin_token}
    )
    assert response.status_code == 404


# ---------- background jobs ----------


def test_no_show_and_completion_jobs(env):
    db = env["db"]
    now = datetime.now(UTC)
    missed = _live_booking(env, minutes_from_now=-40)
    attended = _live_booking(env, user="bob", minutes_from_now=-120, length=60)
    db.add(CheckIn(tenant_id=env["tenant"].id, booking_id=attended.id, method="qr"))
    db.commit()
    with SessionLocal() as s:
        assert jobs.run_mark_no_shows(s, now) == 1
        assert jobs.run_mark_completed(s, now) == 1
        assert jobs.run_mark_no_shows(s, now) == 0  # idempotent
    db.expire_all()
    assert db.get(Booking, missed.id).status == "no_show"
    assert db.get(Booking, attended.id).status == "completed"
    note = db.scalars(select(Notification.type).where(Notification.user_id == env["alice"].id))
    assert "booking_no_show" in list(note)


def test_reminder_job_runs_once(env):
    booking = _live_booking(env, minutes_from_now=30)
    now = datetime.now(UTC)
    with SessionLocal() as s:
        assert jobs.run_send_reminders(s, now) == 1
        assert jobs.run_send_reminders(s, now) == 0
    env["db"].expire_all()
    assert env["db"].get(Booking, booking.id).reminder_sent_at is not None


def test_stale_pending_requests_are_rejected(env):
    db = env["db"]
    start = datetime.now(UTC) - timedelta(minutes=5)
    pending = make_booking(
        db,
        env["tenant"],
        env["resource"],
        env["alice"],
        start,
        start + timedelta(hours=1),
        "pending",
    )
    with SessionLocal() as s:
        assert jobs.run_reject_stale_pending(s, datetime.now(UTC)) == 1
    db.expire_all()
    assert db.get(Booking, pending.id).status == "rejected"


# ---------- notifications and email ----------


def test_emails_are_sent_after_commit(client, env):
    r = env["resource"]
    client.post(f"{API}/bookings", headers=h(env["alice"]), json=slot(r, at(10), at(11)))
    db = env["db"]
    db.expire_all()
    note = db.scalars(select(Notification).where(Notification.user_id == env["alice"].id)).one()
    assert note.email_status == "sent"  # Celery runs eagerly in tests


def test_failed_email_is_retried_then_marked_failed(env):
    db = env["db"]
    note = Notification(
        tenant_id=env["tenant"].id, user_id=env["alice"].id, type="t", title="T", body="B"
    )
    db.add(note)
    with patch("app.tasks.email.send_email", side_effect=OSError("smtp down")):
        db.commit()
        db.refresh(note)
        assert note.email_status == "pending" and note.email_attempts == 1
        for _ in range(4):
            deliver(note.id)
    db.refresh(note)
    assert note.email_status == "failed" and note.email_attempts == 5


def test_retry_job_picks_up_pending_emails(env):
    db = env["db"]
    with patch("app.services.notifications.enqueue_emails"):
        note = Notification(
            tenant_id=env["tenant"].id, user_id=env["bob"].id, type="t", title="T", body="B"
        )
        db.add(note)
        db.commit()
    note.created_at = datetime.now(UTC) - timedelta(minutes=10)
    db.commit()
    with SessionLocal() as s:
        assert jobs.run_retry_pending_emails(s, datetime.now(UTC)) == 1
    db.refresh(note)
    assert note.email_status == "sent"


def test_notifications_api(client, env):
    r = env["resource"]
    client.post(f"{API}/bookings", headers=h(env["alice"]), json=slot(r, at(10), at(11)))
    listing = client.get(f"{API}/notifications", headers=h(env["alice"])).json()
    assert listing["total"] == 1
    note_id = listing["items"][0]["id"]
    count = client.get(f"{API}/notifications/unread-count", headers=h(env["alice"]))
    assert count.json() == {"count": 1}
    assert (
        client.post(f"{API}/notifications/{note_id}/read", headers=h(env["bob"])).status_code == 404
    )
    read = client.post(f"{API}/notifications/{note_id}/read", headers=h(env["alice"]))
    assert read.json()["read_at"] is not None
    assert client.get(f"{API}/notifications/unread-count", headers=h(env["alice"])).json() == {
        "count": 0
    }
    client.post(f"{API}/bookings", headers=h(env["alice"]), json=slot(r, at(12), at(13)))
    assert client.post(f"{API}/notifications/read-all", headers=h(env["alice"])).json() == {
        "count": 0
    }


# ---------- analytics ----------


def test_analytics_numbers_are_exact(client, env, db):
    r = env["resource"]
    other = make_resource(db, env["tenant"], name="Hall 9")
    day = date.today() - timedelta(days=3)
    base = datetime.combine(day, time(0, 0), tzinfo=TZ)

    def past(hour, length, status, resource=r, user="alice"):
        start = datetime.combine(day, time(hour, 0), tzinfo=TZ)
        make_booking(
            db, env["tenant"], resource, env[user], start, start + timedelta(hours=length), status
        )

    past(9, 2, "completed")
    past(12, 1, "no_show")
    past(14, 1, "cancelled", user="bob")
    past(16, 3, "completed", resource=other)

    params = {"from": base.isoformat(), "to": (base + timedelta(days=1)).isoformat()}
    admin = client.get(f"{API}/analytics/dashboard", headers=h(env["admin"]), params=params)
    assert admin.status_code == 200, admin.text
    data = admin.json()
    assert data["total_bookings"] == 4
    assert data["by_status"]["completed"] == 2 and data["by_status"]["no_show"] == 1
    assert data["cancellation_rate_percent"] == 25.0
    assert data["no_show_rate_percent"] == pytest.approx(33.3)
    lab = next(x for x in data["resources"] if x["name"] == "Lab 1")
    # 3 booked hours (2 completed + 1 no-show) out of 12 open hours (08:00-20:00).
    assert lab["booked_hours"] == 3.0 and lab["utilisation_percent"] == 25.0
    # Both resources: 6 booked hours out of 24 open hours.
    assert data["utilisation_percent"] == 25.0
    assert data["peak_hours"][9]["bookings"] == 1 and data["peak_hours"][16]["bookings"] == 1
    assert data["daily"] == [{"date": str(day), "bookings": 4}]
    assert data["cached"] is False
    again = client.get(f"{API}/analytics/dashboard", headers=h(env["admin"]), params=params)
    assert again.json()["cached"] is True

    manager = client.get(
        f"{API}/analytics/dashboard", headers=h(env["manager"]), params=params
    ).json()
    assert manager["total_bookings"] == 3 and manager["total_resources"] == 1
    assert client.get(f"{API}/analytics/dashboard", headers=h(env["alice"])).status_code == 403
    backwards = {"from": params["to"], "to": params["from"]}
    assert (
        client.get(
            f"{API}/analytics/dashboard", headers=h(env["admin"]), params=backwards
        ).status_code
        == 422
    )


def test_analytics_default_period_works_on_empty_data(client, env):
    response = client.get(f"{API}/analytics/dashboard", headers=h(env["admin"]))
    assert response.status_code == 200
    assert response.json()["total_bookings"] == 0 and len(response.json()["peak_hours"]) == 24


# ---------- audit log ----------


def test_audit_log_api(client, env, db):
    r = env["resource"]
    client.post(f"{API}/bookings", headers=h(env["alice"]), json=slot(r, at(10), at(11)))
    logs = client.get(f"{API}/audit-logs", headers=h(env["admin"])).json()
    assert logs["items"][0]["action"] == "booking.created"
    assert logs["items"][0]["actor"]["id"] == str(env["alice"].id)
    filtered = client.get(
        f"{API}/audit-logs", headers=h(env["admin"]), params={"action": "user.created"}
    ).json()
    assert filtered["total"] == 0
    assert client.get(f"{API}/audit-logs", headers=h(env["manager"])).status_code == 403
    rival = make_user(db, make_tenant(db, "rival2"), role="admin")
    assert client.get(f"{API}/audit-logs", headers=h(rival)).json()["total"] == 0
