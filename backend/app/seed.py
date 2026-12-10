"""Demo data for local development and screenshots. Safe to run more than once.

    uv run python -m app.seed

Creates two demo universities (to show tenant isolation) with users,
categories, resources, opening hours, and a few weeks of past and upcoming
bookings so the dashboards have something to show. Everything here is made-up
demo data; none of it is real DTU data.

In production it refuses to run unless you pass --allow-production (for a
public demo site). Then admin and manager accounts get random passwords that
are printed once, so nobody can log in as an admin with a published password.
Student accounts keep the demo password so visitors can try the app.
"""

import random
import secrets
import sys
import uuid
from datetime import UTC, date, datetime, time, timedelta

from sqlalchemy import select

from app.core.config import get_settings
from app.core.permissions import RoleId
from app.core.security import hash_password
from app.db.session import SessionLocal
from app.models import (
    AvailabilitySchedule,
    Booking,
    CheckIn,
    Resource,
    ResourceCategory,
    ResourceManager,
    Tenant,
    User,
)
from app.services.bookings import new_checkin_token
from app.services.tenants import create_tenant
from app.utils.time import local_datetime, zone

DEMO_TENANTS = [
    {"name": "DTU (demo data)", "slug": "dtu", "email_domain": "dtu.example"},
    {
        "name": "Sample University (demo data)",
        "slug": "sample-uni",
        "email_domain": "sample.example",
    },
]

DEMO_USERS = [
    ("admin", "Demo Admin", RoleId.ADMIN, "DemoAdmin#2026"),
    ("manager", "Demo Manager", RoleId.MANAGER, "DemoManager#2026"),
    ("student", "Demo Student", RoleId.STUDENT, "DemoStudent#2026"),
    ("student2", "Second Student", RoleId.STUDENT, "DemoStudent#2026"),
    ("student3", "Third Student", RoleId.STUDENT, "DemoStudent#2026"),
]

CATEGORIES = ["Classrooms", "Seminar halls", "Computer labs", "Sports facilities", "Equipment"]

# name, category, capacity, building, facilities, extra fields, managed by the demo manager
RESOURCES = [
    (
        "Lecture Room LR-101",
        "Classrooms",
        60,
        "Academic Block A",
        ["Projector", "Whiteboard"],
        {},
        False,
    ),
    ("Lecture Room LR-204", "Classrooms", 40, "Academic Block A", ["Smart board"], {}, False),
    (
        "Project Room PR-1",
        "Classrooms",
        8,
        "Library Annexe",
        ["TV screen", "Whiteboard"],
        {},
        False,
    ),
    (
        "Seminar Hall 1",
        "Seminar halls",
        150,
        "Admin Block",
        ["Stage", "Sound system", "Projector", "AC"],
        {"requires_approval": True, "buffer_minutes": 15},
        True,
    ),
    (
        "Conference Room CR-2",
        "Seminar halls",
        16,
        "Admin Block",
        ["Video call kit", "AC"],
        {},
        False,
    ),
    (
        "Computer Lab CL-3",
        "Computer labs",
        40,
        "Academic Block B",
        ["40 PCs", "Projector", "AC"],
        {"max_duration_minutes": 180},
        True,
    ),
    (
        "Badminton Court 1",
        "Sports facilities",
        4,
        "Sports Complex",
        ["Indoor", "Lights"],
        {"opening_time": time(6, 0), "closing_time": time(22, 0), "max_duration_minutes": 60},
        True,
    ),
    (
        "Basketball Court",
        "Sports facilities",
        20,
        "Sports Complex",
        ["Outdoor", "Floodlights"],
        {"opening_time": time(6, 0), "closing_time": time(21, 0)},
        False,
    ),
    (
        "Projector Kit P-07",
        "Equipment",
        1,
        "Media Centre",
        ["Portable projector", "HDMI"],
        {},
        False,
    ),
]

PURPOSES = [
    "Club meeting",
    "Project discussion",
    "Exam revision",
    "Guest lecture",
    "Practice session",
    "Workshop",
    "Team sync",
]


def _ensure_users(db, tenant: Tenant, domain: str, production: bool) -> dict[str, User]:
    users = {}
    for local_part, full_name, role_id, password in DEMO_USERS:
        if production and role_id != RoleId.STUDENT:
            password = secrets.token_urlsafe(12)
        email = f"{local_part}@{domain}"
        user = db.scalars(
            select(User).where(User.tenant_id == tenant.id, User.email == email)
        ).first()
        if user is None:
            user = User(
                tenant_id=tenant.id,
                role_id=role_id,
                email=email,
                full_name=full_name,
                password_hash=hash_password(password),
            )
            db.add(user)
            db.flush()
            print(f"  user {email} / {password}")
        users[local_part] = user
    return users


def _seed_resources(db, tenant: Tenant, users: dict[str, User], small: bool) -> list[Resource]:
    if db.scalar(select(Resource.id).where(Resource.tenant_id == tenant.id)):
        return []
    categories = {}
    for name in CATEGORIES:
        category = ResourceCategory(tenant_id=tenant.id, name=name)
        db.add(category)
        categories[name] = category
    db.flush()
    created = []
    for name, cat, capacity, building, facilities, extra, managed in RESOURCES[
        : 3 if small else None
    ]:
        resource = Resource(
            tenant_id=tenant.id,
            category_id=categories[cat].id,
            name=name,
            capacity=capacity,
            building=building,
            location=f"{building}, demo campus",
            description=f"{name} (demo data).",
            facilities=facilities,
            **extra,
        )
        db.add(resource)
        db.flush()
        if managed:
            db.add(
                ResourceManager(
                    resource_id=resource.id,
                    user_id=users["manager"].id,
                    tenant_id=tenant.id,
                    assigned_by=users["admin"].id,
                )
            )
        if cat == "Computer labs":
            db.add(
                AvailabilitySchedule(
                    resource_id=resource.id, tenant_id=tenant.id, weekday=6, is_closed=True
                )
            )
        created.append(resource)
    print(f"  {len(created)} resources")
    return created


def _seed_bookings(db, tenant: Tenant, users: dict[str, User], resources: list[Resource]) -> None:
    """Past bookings (for analytics) and a few upcoming ones. Never overlapping."""
    rng = random.Random(2026)
    tz = zone(tenant.timezone)
    today = datetime.now(UTC).astimezone(tz).date()
    students = [users["student"], users["student2"], users["student3"]]
    # Keep every demo student under the default limit of 5 upcoming bookings.
    upcoming_left = {users["student"].id: 2, users["student2"].id: 4, users["student3"].id: 4}
    count = 0
    for offset in range(-21, 4):
        day: date = today + timedelta(days=offset)
        for resource in resources:
            if resource.name == "Computer Lab CL-3" and day.weekday() == 6:
                continue
            first = resource.opening_time.hour + 1
            last = resource.closing_time.hour - 2
            hours = sorted(rng.sample(range(first, last), k=min(rng.randint(0, 3), last - first)))
            used_until = -1
            for hour in hours:
                if hour < used_until:
                    continue
                length = rng.choice([1, 1, 2])
                start = local_datetime(day, time(hour, 0), tz)
                end = start + timedelta(hours=length)
                used_until = hour + length + 1
                user = rng.choice(students)
                if offset > 0:
                    if upcoming_left[user.id] == 0:
                        continue
                    upcoming_left[user.id] -= 1
                if offset < 0:
                    status = rng.choices(
                        ["completed", "no_show", "cancelled"], weights=[75, 12, 13]
                    )[0]
                elif offset == 0:
                    continue
                else:
                    status = "pending" if resource.requires_approval else "confirmed"
                booking = Booking(
                    id=uuid.uuid4(),
                    tenant_id=tenant.id,
                    resource_id=resource.id,
                    user_id=user.id,
                    start_at=start,
                    end_at=end,
                    buffer_end_at=end + timedelta(minutes=resource.buffer_minutes or 0),
                    purpose=rng.choice(PURPOSES),
                    attendees=min(resource.capacity, rng.randint(1, 30)),
                    status=status,
                    checkin_token=new_checkin_token() if status == "confirmed" else None,
                    created_at=start - timedelta(days=rng.randint(1, 6)),
                )
                if status == "cancelled":
                    booking.cancelled_at = start - timedelta(hours=rng.randint(3, 30))
                    booking.cancelled_by = user.id
                db.add(booking)
                db.flush()
                if status == "completed":
                    db.add(
                        CheckIn(
                            tenant_id=tenant.id,
                            booking_id=booking.id,
                            checked_in_at=start + timedelta(minutes=rng.randint(0, 10)),
                            verified_by=users["manager"].id,
                            method="qr",
                        )
                    )
                count += 1
    print(f"  {count} demo bookings")


def run(allow_production: bool = False) -> None:
    production = get_settings().is_production
    if production and not allow_production:
        sys.exit("Refusing to seed demo data in production (--allow-production for a demo site).")

    with SessionLocal() as db:
        for index, spec in enumerate(DEMO_TENANTS):
            tenant = db.scalars(select(Tenant).where(Tenant.slug == spec["slug"])).first()
            if tenant is None:
                tenant = create_tenant(db, name=spec["name"], slug=spec["slug"])
                print(f"Created tenant {spec['slug']}")
            else:
                print(f"Tenant {spec['slug']} already exists")
            users = _ensure_users(db, tenant, spec["email_domain"], production)
            resources = _seed_resources(db, tenant, users, small=index > 0)
            if resources:
                _seed_bookings(db, tenant, users, resources)
        db.commit()
    print("Seed complete.")


if __name__ == "__main__":
    run(allow_production="--allow-production" in sys.argv[1:])
