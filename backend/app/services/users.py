"""User management. Every query is limited to the caller's tenant."""

import uuid

from sqlalchemy import delete, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import BadRequest, Conflict, NotFound
from app.core.permissions import RoleId
from app.core.security import hash_password, verify_password
from app.models import ResourceManager, User
from app.services import audit
from app.services.auth import normalise_email, revoke_all_for_user
from app.utils.search import ESCAPE, contains_pattern

ROLE_IDS = {"student": RoleId.STUDENT, "manager": RoleId.MANAGER, "admin": RoleId.ADMIN}


def get_user_in_tenant(db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID) -> User:
    user = db.get(User, user_id)
    # A user from another tenant gets the same 404 as a user that does not exist,
    # so tenants cannot even learn which ids exist elsewhere.
    if user is None or user.tenant_id != tenant_id:
        raise NotFound("User not found")
    return user


def list_users(
    db: Session,
    tenant_id: uuid.UUID,
    *,
    role: str | None,
    search: str | None,
    is_active: bool | None,
    limit: int,
    offset: int,
) -> tuple[list[User], int]:
    query = select(User).where(User.tenant_id == tenant_id)
    if role:
        query = query.where(User.role_id == ROLE_IDS[role])
    if is_active is not None:
        query = query.where(User.is_active == is_active)
    if search:
        pattern = contains_pattern(search)
        query = query.where(
            or_(
                User.email.like(pattern, escape=ESCAPE),
                func.lower(User.full_name).like(pattern, escape=ESCAPE),
            )
        )
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(query.order_by(User.created_at.desc(), User.id).limit(limit).offset(offset))
    return list(rows.unique()), total


def create_user(
    db: Session,
    *,
    admin: User,
    email: str,
    full_name: str,
    password: str,
    role: str,
    ip: str,
) -> User:
    email = normalise_email(email)
    if db.scalar(select(User.id).where(User.tenant_id == admin.tenant_id, User.email == email)):
        raise Conflict("An account with this email already exists")
    user = User(
        tenant_id=admin.tenant_id,
        role_id=ROLE_IDS[role],
        email=email,
        full_name=full_name,
        password_hash=hash_password(password),
    )
    db.add(user)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise Conflict("An account with this email already exists")
    audit.record(
        db,
        tenant_id=admin.tenant_id,
        actor_id=admin.id,
        action="user.created",
        entity_type="user",
        entity_id=user.id,
        details={"role": role},
        ip=ip,
    )
    db.commit()
    db.refresh(user)
    return user


def update_user(
    db: Session,
    *,
    admin: User,
    user_id: uuid.UUID,
    full_name: str | None,
    role: str | None,
    is_active: bool | None,
    ip: str,
) -> User:
    user = get_user_in_tenant(db, admin.tenant_id, user_id)
    if user.id == admin.id and ((role is not None and role != "admin") or is_active is False):
        raise BadRequest("You cannot remove your own admin role or deactivate yourself")

    changes: dict[str, object] = {}
    if full_name is not None and full_name != user.full_name:
        changes["full_name"] = full_name
        user.full_name = full_name
    if role is not None and ROLE_IDS[role] != user.role_id:
        changes["role"] = {"from": user.role.name, "to": role}
        if user.role_id == RoleId.MANAGER:
            db.execute(delete(ResourceManager).where(ResourceManager.user_id == user.id))
        user.role_id = ROLE_IDS[role]
    if is_active is not None and is_active != user.is_active:
        changes["is_active"] = is_active
        user.is_active = is_active
        if not is_active:
            revoke_all_for_user(db, user.id)

    if changes:
        audit.record(
            db,
            tenant_id=admin.tenant_id,
            actor_id=admin.id,
            action="user.updated",
            entity_type="user",
            entity_id=user.id,
            details=changes,
            ip=ip,
        )
    db.commit()
    db.refresh(user)
    return user


def update_me(db: Session, *, user: User, full_name: str) -> User:
    user.full_name = full_name
    db.commit()
    db.refresh(user)
    return user


def change_password(
    db: Session, *, user: User, current_password: str, new_password: str, ip: str
) -> None:
    if not verify_password(current_password, user.password_hash):
        raise BadRequest("Current password is incorrect")
    user.password_hash = hash_password(new_password)
    # Log out every session, including this one: the client must log in again.
    revoke_all_for_user(db, user.id)
    audit.record(
        db,
        tenant_id=user.tenant_id,
        actor_id=user.id,
        action="user.password_changed",
        entity_type="user",
        entity_id=user.id,
        ip=ip,
    )
    db.commit()
