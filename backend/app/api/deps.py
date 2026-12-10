"""Reusable FastAPI dependencies.

A dependency is a function FastAPI runs before the endpoint. Its return value is
passed into the endpoint. We use them for: a database session, the logged-in
user, and permission checks.
"""

from collections.abc import Callable
from typing import Annotated

import jwt
from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.errors import Forbidden, Unauthorized
from app.core.permissions import Perm
from app.core.security import decode_access_token
from app.db.session import get_db
from app.models import User

DbSession = Annotated[Session, Depends(get_db)]

_bearer = HTTPBearer(auto_error=False, description="Access token from /auth/login")

_AUTH_HEADERS = {"WWW-Authenticate": "Bearer"}


def get_current_user(
    db: DbSession,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> User:
    if credentials is None:
        raise Unauthorized("Not authenticated", headers=_AUTH_HEADERS)
    try:
        claims = decode_access_token(credentials.credentials)
    except jwt.PyJWTError:
        raise Unauthorized("Invalid or expired access token", headers=_AUTH_HEADERS)

    # The user is loaded from the database on every request, so a deactivated
    # account or a changed role takes effect immediately.
    user = db.get(User, claims.user_id)
    if (
        user is None
        or user.tenant_id != claims.tenant_id
        or not user.is_active
        or not user.tenant.is_active
    ):
        raise Unauthorized("Invalid or expired access token", headers=_AUTH_HEADERS)
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def require_permission(permission: Perm) -> Callable[[User], User]:
    """Dependency factory: `Depends(require_permission(Perm.USERS_MANAGE))`."""

    def checker(user: CurrentUser) -> User:
        if permission.value not in user.permission_codes:
            raise Forbidden("You do not have permission to do this")
        return user

    return checker


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


ClientIP = Annotated[str, Depends(client_ip)]
