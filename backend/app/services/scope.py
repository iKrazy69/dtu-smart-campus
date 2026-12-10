"""Object-level access ("which objects may this user touch?").

Permissions say WHAT kind of action a role may do. These helpers answer WHICH
objects: admins act on their whole tenant, managers only on resources assigned
to them, students only on their own bookings.
"""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import Forbidden, NotFound
from app.core.permissions import RoleId
from app.models import Resource, ResourceManager, User


def is_admin(user: User) -> bool:
    return user.role_id == RoleId.ADMIN


def get_resource_in_tenant(
    db: Session,
    tenant_id: uuid.UUID,
    resource_id: uuid.UUID,
    *,
    for_update: bool = False,
) -> Resource:
    query = select(Resource).where(Resource.id == resource_id, Resource.tenant_id == tenant_id)
    if for_update:
        # Locks only the resources row (not the joined category).
        query = query.with_for_update(of=Resource)
    resource = db.scalars(query).first()
    if resource is None:
        raise NotFound("Resource not found")
    return resource


def get_visible_resource(db: Session, user: User, resource_id: uuid.UUID) -> Resource:
    """Like get_resource_in_tenant, but inactive resources are hidden from non-managers."""
    resource = get_resource_in_tenant(db, user.tenant_id, resource_id)
    if resource.status == "inactive" and not can_manage(db, user, resource.id):
        raise NotFound("Resource not found")
    return resource


def managed_resource_ids(db: Session, user: User) -> set[uuid.UUID]:
    return set(
        db.scalars(select(ResourceManager.resource_id).where(ResourceManager.user_id == user.id))
    )


def can_manage(db: Session, user: User, resource_id: uuid.UUID) -> bool:
    if is_admin(user):
        return True
    if user.role_id != RoleId.MANAGER:
        return False
    return (
        db.scalar(
            select(ResourceManager.user_id).where(
                ResourceManager.user_id == user.id, ResourceManager.resource_id == resource_id
            )
        )
        is not None
    )


def require_can_manage(db: Session, user: User, resource_id: uuid.UUID) -> None:
    if not can_manage(db, user, resource_id):
        raise Forbidden("You do not manage this resource")
