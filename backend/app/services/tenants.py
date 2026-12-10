"""Tenant (university) lookups and creation."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import BookingPolicy, Tenant


def list_public_tenants(db: Session) -> list[Tenant]:
    return list(db.scalars(select(Tenant).where(Tenant.is_active).order_by(Tenant.name)))


def get_active_tenant_by_slug(db: Session, slug: str) -> Tenant | None:
    return db.scalars(select(Tenant).where(Tenant.slug == slug, Tenant.is_active)).first()


def create_tenant(
    db: Session,
    *,
    name: str,
    slug: str,
    timezone: str = "Asia/Kolkata",
    allowed_email_domain: str | None = None,
) -> Tenant:
    """Create a tenant together with its default booking policy (caller commits)."""
    tenant = Tenant(
        name=name,
        slug=slug,
        timezone=timezone,
        allowed_email_domain=allowed_email_domain.lower() if allowed_email_domain else None,
    )
    db.add(tenant)
    db.flush()
    db.add(BookingPolicy(tenant_id=tenant.id))
    return tenant
