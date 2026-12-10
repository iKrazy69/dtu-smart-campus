"""Demo data for local development. Safe to run more than once.

    uv run python -m app.seed

Creates two demo universities (to show tenant isolation) and one admin, one
manager and one student in each. All of it is made-up demo data; none of it
is real DTU data. Refuses to run when ENVIRONMENT=production.
"""

import sys

from sqlalchemy import select

from app.core.config import get_settings
from app.core.permissions import RoleId
from app.core.security import hash_password
from app.db.session import SessionLocal
from app.models import Tenant, User
from app.services.tenants import create_tenant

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
]


def run() -> None:
    if get_settings().is_production:
        sys.exit("Refusing to seed demo data in production.")

    with SessionLocal() as db:
        for spec in DEMO_TENANTS:
            tenant = db.scalars(select(Tenant).where(Tenant.slug == spec["slug"])).first()
            if tenant is None:
                tenant = create_tenant(db, name=spec["name"], slug=spec["slug"])
                print(f"Created tenant {spec['slug']}")
            for local_part, full_name, role_id, password in DEMO_USERS:
                email = f"{local_part}@{spec['email_domain']}"
                exists = db.scalar(
                    select(User.id).where(User.tenant_id == tenant.id, User.email == email)
                )
                if exists:
                    continue
                db.add(
                    User(
                        tenant_id=tenant.id,
                        role_id=role_id,
                        email=email,
                        full_name=full_name,
                        password_hash=hash_password(password),
                    )
                )
                print(f"  user {email} / {password}")
        db.commit()
    print("Seed complete.")


if __name__ == "__main__":
    run()
