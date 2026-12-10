"""Registration, login, refresh token rotation and logout.

Refresh token rotation in one picture:

    login      -> token A (family F)
    refresh A  -> A revoked, token B (family F)
    refresh B  -> B revoked, token C (family F)
    refresh A  -> A is already revoked: someone is replaying an old token.
                  Treat it as theft and revoke the whole family F (B and C too).
"""

import uuid
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import Conflict, Forbidden, NotFound, Unauthorized, UnprocessableEntity
from app.core.permissions import RoleId
from app.core.security import (
    burn_password_check_time,
    create_access_token,
    hash_password,
    hash_token,
    new_refresh_token,
    password_needs_rehash,
    verify_password,
)
from app.models import RefreshToken, User
from app.services import audit
from app.services.tenants import get_active_tenant_by_slug
from app.utils.time import utcnow

INVALID_LOGIN = "Invalid email or password"
INVALID_REFRESH = "Your session has expired. Please log in again."


@dataclass
class IssuedTokens:
    user: User
    access_token: str
    refresh_token: str


def normalise_email(email: str) -> str:
    return email.strip().lower()


def register_student(
    db: Session, *, tenant_slug: str, email: str, full_name: str, password: str, ip: str
) -> User:
    tenant = get_active_tenant_by_slug(db, tenant_slug)
    if tenant is None:
        raise NotFound("University not found")

    email = normalise_email(email)
    domain = tenant.allowed_email_domain
    if domain and not email.endswith("@" + domain):
        raise UnprocessableEntity(f"Registration is limited to @{domain} email addresses")

    exists = db.scalar(select(User.id).where(User.tenant_id == tenant.id, User.email == email))
    if exists:
        raise Conflict("An account with this email already exists")

    user = User(
        tenant_id=tenant.id,
        role_id=RoleId.STUDENT,
        email=email,
        full_name=full_name,
        password_hash=hash_password(password),
    )
    db.add(user)
    try:
        db.flush()
    except IntegrityError:
        # Two sign-ups with the same email at the same moment: the UNIQUE
        # constraint lets only one through.
        db.rollback()
        raise Conflict("An account with this email already exists")
    audit.record(
        db,
        tenant_id=tenant.id,
        actor_id=user.id,
        action="user.registered",
        entity_type="user",
        entity_id=user.id,
        ip=ip,
    )
    db.commit()
    db.refresh(user)
    return user


def _new_refresh_row(
    db: Session, user_id: uuid.UUID, family_id: uuid.UUID
) -> tuple[str, RefreshToken]:
    """Create a refresh token. Returns the plain token (for the cookie) and its row."""
    plain = new_refresh_token()
    row = RefreshToken(
        id=uuid.uuid4(),
        user_id=user_id,
        family_id=family_id,
        token_hash=hash_token(plain),
        expires_at=utcnow() + timedelta(days=get_settings().refresh_token_days),
    )
    db.add(row)
    return plain, row


def _access_token_for(user: User) -> str:
    return create_access_token(user.id, user.tenant_id, user.role.name)


def login(db: Session, *, tenant_slug: str, email: str, password: str, ip: str) -> IssuedTokens:
    tenant = get_active_tenant_by_slug(db, tenant_slug)
    user = None
    if tenant is not None:
        user = db.scalars(
            select(User).where(User.tenant_id == tenant.id, User.email == normalise_email(email))
        ).first()
    if user is None:
        burn_password_check_time(password)
        raise Unauthorized(INVALID_LOGIN)
    if not verify_password(password, user.password_hash):
        audit.record(
            db,
            tenant_id=user.tenant_id,
            actor_id=user.id,
            action="auth.login_failed",
            entity_type="user",
            entity_id=user.id,
            ip=ip,
        )
        db.commit()
        raise Unauthorized(INVALID_LOGIN)
    if not user.is_active:
        # Only revealed after a correct password, so it does not help guessing.
        raise Forbidden("This account has been deactivated. Contact your administrator.")

    if password_needs_rehash(user.password_hash):
        user.password_hash = hash_password(password)
    user.last_login_at = utcnow()
    refresh_plain, _ = _new_refresh_row(db, user.id, family_id=uuid.uuid4())
    audit.record(
        db,
        tenant_id=user.tenant_id,
        actor_id=user.id,
        action="auth.login",
        entity_type="user",
        entity_id=user.id,
        ip=ip,
    )
    db.commit()
    return IssuedTokens(user, _access_token_for(user), refresh_plain)


def revoke_family(db: Session, family_id: uuid.UUID) -> None:
    db.execute(
        update(RefreshToken)
        .where(RefreshToken.family_id == family_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=utcnow())
    )


def revoke_all_for_user(db: Session, user_id: uuid.UUID) -> None:
    db.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=utcnow())
    )


def rotate_refresh_token(db: Session, *, refresh_token: str | None, ip: str) -> IssuedTokens:
    if not refresh_token:
        raise Unauthorized(INVALID_REFRESH)

    # FOR UPDATE: if the same token is sent twice at once, the second request
    # waits for the first and then sees it as already used.
    row = db.scalars(
        select(RefreshToken)
        .where(RefreshToken.token_hash == hash_token(refresh_token))
        .with_for_update()
    ).first()
    if row is None:
        raise Unauthorized(INVALID_REFRESH)

    user = db.get(User, row.user_id)
    if row.revoked_at is not None:
        revoke_family(db, row.family_id)
        if user is not None:
            audit.record(
                db,
                tenant_id=user.tenant_id,
                actor_id=user.id,
                action="auth.refresh_token_reuse_detected",
                entity_type="user",
                entity_id=user.id,
                details={"family_id": str(row.family_id)},
                ip=ip,
            )
        db.commit()
        raise Unauthorized(INVALID_REFRESH)

    if row.expires_at <= utcnow() or user is None or not user.is_active:
        revoke_family(db, row.family_id)
        db.commit()
        raise Unauthorized(INVALID_REFRESH)
    if not user.tenant.is_active:
        raise Unauthorized(INVALID_REFRESH)

    new_plain, new_row = _new_refresh_row(db, user.id, row.family_id)
    # Insert the new row first: the old row's replaced_by_id must point at an existing row.
    db.flush()
    row.revoked_at = utcnow()
    row.replaced_by_id = new_row.id
    db.commit()
    return IssuedTokens(user, _access_token_for(user), new_plain)


def logout(db: Session, *, refresh_token: str | None) -> None:
    if not refresh_token:
        return
    row = db.scalars(
        select(RefreshToken).where(RefreshToken.token_hash == hash_token(refresh_token))
    ).first()
    if row is not None:
        revoke_family(db, row.family_id)
        db.commit()
