"""Tests that the DATABASE itself enforces the important rules.

These tests insert rows with plain SQL, skipping all Python business logic, to
prove PostgreSQL alone refuses bad data. The booking service (Phase 5) adds
friendly checks on top, but these constraints are the final guarantee.
"""

import threading
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from psycopg import errors as pg_errors
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError, IntegrityError

from app.core.permissions import ROLE_NAMES, ROLE_PERMISSIONS
from app.db.session import engine
from app.models import Role
from tests.factories import make_resource, make_tenant, make_user

T0 = datetime(2030, 1, 7, 10, 0, tzinfo=UTC)

INSERT_BOOKING = text(
    """
    INSERT INTO bookings (tenant_id, resource_id, user_id, start_at, end_at, buffer_end_at,
                          purpose, status)
    VALUES (:tenant_id, :resource_id, :user_id, :start_at, :end_at, :buffer_end_at,
            'test', :status)
    """
)


def booking_params(tenant, resource, user, start, end, *, buffer_minutes=0, status="confirmed"):
    return {
        "tenant_id": tenant.id,
        "resource_id": resource.id,
        "user_id": user.id,
        "start_at": start,
        "end_at": end,
        "buffer_end_at": end + timedelta(minutes=buffer_minutes),
        "status": status,
    }


def insert_booking(**params):
    with engine.begin() as conn:
        conn.execute(INSERT_BOOKING, params)


def sqlstate(exc: DBAPIError) -> str | None:
    return getattr(exc.orig, "sqlstate", None)


@pytest.fixture
def world(db):
    tenant = make_tenant(db, "alpha")
    resource = make_resource(db, tenant)
    alice = make_user(db, tenant)
    bob = make_user(db, tenant)
    return {"db": db, "tenant": tenant, "resource": resource, "alice": alice, "bob": bob}


def test_roles_and_permissions_seed_matches_code(db):
    roles = {role.id: role for role in db.scalars(select(Role))}
    assert {rid: role.name for rid, role in roles.items()} == {
        int(k): v for k, v in ROLE_NAMES.items()
    }
    for role_id, expected in ROLE_PERMISSIONS.items():
        assert {p.code for p in roles[int(role_id)].permissions} == {p.value for p in expected}


def test_overlapping_bookings_are_rejected(world):
    t, r = world["tenant"], world["resource"]
    insert_booking(**booking_params(t, r, world["alice"], T0, T0 + timedelta(hours=1)))
    with pytest.raises(IntegrityError) as exc:
        insert_booking(
            **booking_params(
                t, r, world["bob"], T0 + timedelta(minutes=30), T0 + timedelta(minutes=90)
            )
        )
    assert sqlstate(exc.value) == pg_errors.ExclusionViolation.sqlstate == "23P01"


def test_back_to_back_bookings_are_allowed(world):
    t, r = world["tenant"], world["resource"]
    insert_booking(**booking_params(t, r, world["alice"], T0, T0 + timedelta(hours=1)))
    insert_booking(
        **booking_params(t, r, world["bob"], T0 + timedelta(hours=1), T0 + timedelta(hours=2))
    )


def test_same_time_on_different_resources_is_allowed(world):
    other = make_resource(world["db"], world["tenant"])
    t = world["tenant"]
    insert_booking(
        **booking_params(t, world["resource"], world["alice"], T0, T0 + timedelta(hours=1))
    )
    insert_booking(**booking_params(t, other, world["bob"], T0, T0 + timedelta(hours=1)))


@pytest.mark.parametrize("status", ["cancelled", "rejected"])
def test_cancelled_or_rejected_bookings_free_the_slot(world, status):
    t, r = world["tenant"], world["resource"]
    insert_booking(
        **booking_params(t, r, world["alice"], T0, T0 + timedelta(hours=1), status=status)
    )
    insert_booking(**booking_params(t, r, world["bob"], T0, T0 + timedelta(hours=1)))


@pytest.mark.parametrize("status", ["pending", "confirmed", "completed", "no_show"])
def test_slot_holding_statuses_block_the_slot(world, status):
    t, r = world["tenant"], world["resource"]
    insert_booking(
        **booking_params(t, r, world["alice"], T0, T0 + timedelta(hours=1), status=status)
    )
    with pytest.raises(IntegrityError):
        insert_booking(**booking_params(t, r, world["bob"], T0, T0 + timedelta(hours=1)))


def test_buffer_time_keeps_a_gap_after_a_booking(world):
    t, r = world["tenant"], world["resource"]
    end = T0 + timedelta(hours=1)
    insert_booking(**booking_params(t, r, world["alice"], T0, end, buffer_minutes=15))
    with pytest.raises(IntegrityError):
        insert_booking(**booking_params(t, r, world["bob"], end, end + timedelta(hours=1)))
    gap_end = end + timedelta(minutes=15)
    insert_booking(**booking_params(t, r, world["bob"], gap_end, gap_end + timedelta(hours=1)))


def test_end_must_be_after_start(world):
    t, r = world["tenant"], world["resource"]
    with pytest.raises(IntegrityError) as exc:
        insert_booking(**booking_params(t, r, world["alice"], T0, T0))
    assert sqlstate(exc.value) == "23514"


def test_unknown_status_is_rejected(world):
    t, r = world["tenant"], world["resource"]
    with pytest.raises(IntegrityError):
        insert_booking(
            **booking_params(t, r, world["alice"], T0, T0 + timedelta(hours=1), status="maybe")
        )


def test_booking_cannot_mix_tenants(world):
    """A booking in tenant B must not point at tenant A's resource (composite FK)."""
    other_tenant = make_tenant(world["db"], "beta")
    intruder = make_user(world["db"], other_tenant)
    params = booking_params(other_tenant, world["resource"], intruder, T0, T0 + timedelta(hours=1))
    with pytest.raises(IntegrityError) as exc:
        insert_booking(**params)
    assert sqlstate(exc.value) == "23503"


def test_simultaneous_conflicting_inserts_only_one_wins(world):
    """Twenty threads insert the same slot at the same instant. Exactly one succeeds.

    Without any application lock, PostgreSQL rejects the losers either with an
    exclusion violation (23P01) or, when two waiting inserts block each other,
    by aborting one as a deadlock (40P01). Either way only one row is saved.
    The booking service avoids the deadlock path by locking the resource row first.
    """
    t, r = world["tenant"], world["resource"]
    users = [make_user(world["db"], t) for _ in range(20)]
    barrier = threading.Barrier(len(users))
    results: list[str] = []
    lock = threading.Lock()

    def attempt(user):
        params = booking_params(t, r, user, T0, T0 + timedelta(hours=1))
        with engine.connect() as conn:
            barrier.wait()
            try:
                with conn.begin():
                    conn.execute(INSERT_BOOKING, params)
                outcome = "ok"
            except DBAPIError as exc:
                outcome = sqlstate(exc) or "db-error"
        with lock:
            results.append(outcome)

    threads = [threading.Thread(target=attempt, args=(u,)) for u in users]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert results.count("ok") == 1
    assert all(r in ("ok", "23P01", "40P01") for r in results), results
    with engine.connect() as conn:
        count = conn.scalar(
            text("SELECT count(*) FROM bookings WHERE resource_id = :r"), {"r": r.id}
        )
    assert count == 1


def _confirmed_booking_id(world) -> uuid.UUID:
    t, r = world["tenant"], world["resource"]
    with engine.begin() as conn:
        return conn.scalar(
            text(
                """
                INSERT INTO bookings (tenant_id, resource_id, user_id, start_at, end_at,
                                      buffer_end_at, purpose, status)
                VALUES (:t, :r, :u, :s, :e, :e, 'x', 'confirmed') RETURNING id
                """
            ),
            {"t": t.id, "r": r.id, "u": world["alice"].id, "s": T0, "e": T0 + timedelta(hours=1)},
        )


def test_a_booking_can_be_checked_in_only_once(world):
    booking_id = _confirmed_booking_id(world)
    insert = text("INSERT INTO checkins (tenant_id, booking_id, method) VALUES (:t, :b, 'qr')")
    with engine.begin() as conn:
        conn.execute(insert, {"t": world["tenant"].id, "b": booking_id})
    with pytest.raises(IntegrityError) as exc, engine.begin() as conn:
        conn.execute(insert, {"t": world["tenant"].id, "b": booking_id})
    assert sqlstate(exc.value) == "23505"


def test_two_waitlist_offers_cannot_overlap(world):
    t, r = world["tenant"], world["resource"]
    insert = text(
        """
        INSERT INTO waitlist_entries (tenant_id, resource_id, user_id, start_at, end_at, purpose,
                                      status, offered_at, offer_expires_at)
        VALUES (:t, :r, :u, :s, :e, 'x', 'offered', now(), now() + interval '30 minutes')
        """
    )
    with engine.begin() as conn:
        conn.execute(
            insert,
            {"t": t.id, "r": r.id, "u": world["alice"].id, "s": T0, "e": T0 + timedelta(hours=1)},
        )
    with pytest.raises(IntegrityError) as exc, engine.begin() as conn:
        conn.execute(
            insert,
            {
                "t": t.id,
                "r": r.id,
                "u": world["bob"].id,
                "s": T0 + timedelta(minutes=30),
                "e": T0 + timedelta(hours=2),
            },
        )
    assert sqlstate(exc.value) == "23P01"


def test_user_cannot_join_same_waitlist_slot_twice(world):
    t, r = world["tenant"], world["resource"]
    insert = text(
        """
        INSERT INTO waitlist_entries (tenant_id, resource_id, user_id, start_at, end_at, purpose)
        VALUES (:t, :r, :u, :s, :e, 'x')
        """
    )
    params = {"t": t.id, "r": r.id, "u": world["alice"].id, "s": T0, "e": T0 + timedelta(hours=1)}
    with engine.begin() as conn:
        conn.execute(insert, params)
    with pytest.raises(IntegrityError), engine.begin() as conn:
        conn.execute(insert, params)


def test_emails_must_be_stored_lowercase(world):
    with pytest.raises(IntegrityError) as exc, engine.begin() as conn:
        conn.execute(
            text(
                """
                INSERT INTO users (tenant_id, role_id, email, full_name, password_hash)
                VALUES (:t, 1, 'Mixed@Example.com', 'x', 'x')
                """
            ),
            {"t": world["tenant"].id},
        )
    assert sqlstate(exc.value) == "23514"


def test_same_email_allowed_in_different_tenants(db):
    a = make_tenant(db, "uni-a")
    b = make_tenant(db, "uni-b")
    make_user(db, a, email="same@example.com")
    make_user(db, b, email="same@example.com")
    with pytest.raises(IntegrityError):
        make_user(db, a, email="same@example.com")
