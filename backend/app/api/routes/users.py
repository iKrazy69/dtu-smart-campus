"""User endpoints.

/users/me...    any logged-in user, about themselves.
/users...       admins only (permission users:manage), limited to their own tenant.
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status

from app.api.deps import ClientIP, CurrentUser, DbSession, require_permission
from app.core.permissions import Perm
from app.models import User
from app.schemas.common import Page
from app.schemas.user import (
    MeOut,
    MeUpdate,
    PasswordChange,
    RoleName,
    UserCreate,
    UserOut,
    UserUpdate,
)
from app.services import users as user_service
from app.services.presenters import me_out

router = APIRouter(prefix="/users", tags=["users"])

AdminUser = Annotated[User, Depends(require_permission(Perm.USERS_MANAGE))]


@router.get("/me")
def read_me(user: CurrentUser) -> MeOut:
    return me_out(user)


@router.patch("/me")
def update_me(body: MeUpdate, user: CurrentUser, db: DbSession) -> MeOut:
    return me_out(user_service.update_me(db, user=user, full_name=body.full_name))


@router.post("/me/password", status_code=status.HTTP_204_NO_CONTENT)
def change_my_password(
    body: PasswordChange, user: CurrentUser, db: DbSession, ip: ClientIP
) -> None:
    """Change password. Every session is logged out, so the app must log in again."""
    user_service.change_password(
        db,
        user=user,
        current_password=body.current_password,
        new_password=body.new_password,
        ip=ip,
    )


@router.get("")
def list_users(
    admin: AdminUser,
    db: DbSession,
    role: RoleName | None = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
    is_active: bool | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> Page[UserOut]:
    rows, total = user_service.list_users(
        db, admin.tenant_id, role=role, search=q, is_active=is_active, limit=limit, offset=offset
    )
    return Page[UserOut](
        items=[UserOut.model_validate(u) for u in rows], total=total, limit=limit, offset=offset
    )


@router.post("", status_code=status.HTTP_201_CREATED)
def create_user(body: UserCreate, admin: AdminUser, db: DbSession, ip: ClientIP) -> UserOut:
    user = user_service.create_user(
        db,
        admin=admin,
        email=body.email,
        full_name=body.full_name,
        password=body.password,
        role=body.role,
        ip=ip,
    )
    return UserOut.model_validate(user)


@router.get("/{user_id}")
def get_user(user_id: uuid.UUID, admin: AdminUser, db: DbSession) -> UserOut:
    return UserOut.model_validate(user_service.get_user_in_tenant(db, admin.tenant_id, user_id))


@router.patch("/{user_id}")
def update_user(
    user_id: uuid.UUID, body: UserUpdate, admin: AdminUser, db: DbSession, ip: ClientIP
) -> UserOut:
    user = user_service.update_user(
        db,
        admin=admin,
        user_id=user_id,
        full_name=body.full_name,
        role=body.role,
        is_active=body.is_active,
        ip=ip,
    )
    return UserOut.model_validate(user)
