"""Helpers that create test data with sensible defaults."""

import uuid
from datetime import time

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.permissions import RoleId
from app.core.security import hash_password
from app.models import Resource, ResourceCategory, Tenant, User
from app.services.tenants import create_tenant

DEFAULT_PASSWORD = "Correct-Horse-42"

ROLE_IDS = {"student": RoleId.STUDENT, "manager": RoleId.MANAGER, "admin": RoleId.ADMIN}


def make_tenant(db: Session, slug: str | None = None, **kwargs: object) -> Tenant:
    slug = slug or f"uni-{uuid.uuid4().hex[:8]}"
    tenant = create_tenant(db, name=kwargs.pop("name", slug.upper()), slug=slug, **kwargs)
    db.commit()
    return tenant


def make_user(
    db: Session,
    tenant: Tenant,
    role: str = "student",
    email: str | None = None,
    password: str = DEFAULT_PASSWORD,
    is_active: bool = True,
) -> User:
    user = User(
        tenant_id=tenant.id,
        role_id=ROLE_IDS[role],
        email=email or f"{role}-{uuid.uuid4().hex[:8]}@example.com",
        full_name=f"Test {role.title()}",
        password_hash=hash_password(password),
        is_active=is_active,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def make_resource(db: Session, tenant: Tenant, name: str | None = None) -> Resource:
    category = ResourceCategory(tenant_id=tenant.id, name=f"Category {uuid.uuid4().hex[:6]}")
    db.add(category)
    db.flush()
    resource = Resource(
        tenant_id=tenant.id,
        category_id=category.id,
        name=name or f"Room {uuid.uuid4().hex[:6]}",
        capacity=30,
        opening_time=time(8, 0),
        closing_time=time(20, 0),
    )
    db.add(resource)
    db.commit()
    return resource


def login(client: TestClient, tenant: Tenant, user: User, password: str = DEFAULT_PASSWORD):
    return client.post(
        "/api/v1/auth/login",
        json={"tenant_slug": tenant.slug, "email": user.email, "password": password},
    )


def auth_headers(client: TestClient, tenant: Tenant, user: User) -> dict[str, str]:
    response = login(client, tenant, user)
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def make_booking(
    db: Session,
    tenant: Tenant,
    resource: Resource,
    user: User,
    start,
    end,
    status: str = "confirmed",
    buffer_minutes: int = 0,
):
    from datetime import timedelta

    from app.models import Booking

    booking = Booking(
        tenant_id=tenant.id,
        resource_id=resource.id,
        user_id=user.id,
        start_at=start,
        end_at=end,
        buffer_end_at=end + timedelta(minutes=buffer_minutes),
        purpose="Test booking",
        status=status,
        checkin_token=uuid.uuid4().hex if status == "confirmed" else None,
    )
    db.add(booking)
    db.commit()
    return booking


def assign_manager(db: Session, resource: Resource, manager: User) -> None:
    from app.models import ResourceManager

    db.add(
        ResourceManager(resource_id=resource.id, user_id=manager.id, tenant_id=resource.tenant_id)
    )
    db.commit()


def token_headers(user: User) -> dict[str, str]:
    """An access token made directly, without calling /auth/login (no rate limit)."""
    from app.core.security import create_access_token

    token = create_access_token(user.id, user.tenant_id, user.role.name)
    return {"Authorization": f"Bearer {token}"}
