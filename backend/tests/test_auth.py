"""Authentication: register, login, tokens, refresh rotation, logout, rate limits."""

import uuid
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.config import get_settings
from app.core.security import create_access_token, hash_token
from app.main import app
from app.models import AuditLog, RefreshToken, User
from tests.factories import DEFAULT_PASSWORD, auth_headers, login, make_tenant, make_user

REGISTER = "/api/v1/auth/register"
LOGIN = "/api/v1/auth/login"
REFRESH = "/api/v1/auth/refresh"
LOGOUT = "/api/v1/auth/logout"
ME = "/api/v1/auth/me"


@pytest.fixture
def tenant(db):
    return make_tenant(db, "dtu-test")


def register_body(tenant, **overrides):
    body = {
        "tenant_slug": tenant.slug,
        "email": "new.student@example.com",
        "full_name": "New Student",
        "password": "Very-Secure-123",
    }
    body.update(overrides)
    return body


def csrf_headers(client: TestClient) -> dict[str, str]:
    return {"X-CSRF-Token": client.cookies.get("csrf_token") or ""}


def replay_refresh(refresh_token: str, csrf: str):
    """Send a specific refresh token from a fresh client (like an attacker would)."""
    other = TestClient(app)
    return other.post(
        REFRESH,
        headers={
            "Cookie": f"refresh_token={refresh_token}; csrf_token={csrf}",
            "X-CSRF-Token": csrf,
        },
    )


# ---------- registration ----------


def test_register_creates_a_student(client, tenant, db):
    response = client.post(REGISTER, json=register_body(tenant))
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["role"] == "student"
    assert body["email"] == "new.student@example.com"
    assert "password" not in response.text and "password_hash" not in response.text
    stored = db.scalars(select(User).where(User.email == "new.student@example.com")).one()
    assert stored.password_hash.startswith("$argon2")


def test_register_cannot_choose_a_role(client, tenant):
    response = client.post(REGISTER, json=register_body(tenant, role="admin"))
    assert response.status_code == 422


def test_register_rejects_duplicate_email_case_insensitive(client, tenant):
    assert client.post(REGISTER, json=register_body(tenant)).status_code == 201
    again = client.post(REGISTER, json=register_body(tenant, email="NEW.Student@Example.com"))
    assert again.status_code == 409


@pytest.mark.parametrize(
    "overrides",
    [
        {"password": "Zq9-xy"},
        {"email": "not-an-email"},
        {"full_name": ""},
        {"tenant_slug": "Bad Slug!"},
    ],
)
def test_register_validates_input(client, tenant, overrides):
    response = client.post(REGISTER, json=register_body(tenant, **overrides))
    assert response.status_code == 422
    # The rejected values (which could include a password) are not echoed back.
    assert "Zq9-xy" not in response.text


def test_register_unknown_university(client, tenant):
    response = client.post(REGISTER, json=register_body(tenant, tenant_slug="nowhere"))
    assert response.status_code == 404


def test_register_respects_allowed_email_domain(client, db):
    restricted = make_tenant(db, "restricted", allowed_email_domain="uni.example")
    bad = client.post(REGISTER, json=register_body(restricted, email="me@gmail.com"))
    assert bad.status_code == 422
    good = client.post(REGISTER, json=register_body(restricted, email="me@uni.example"))
    assert good.status_code == 201


# ---------- login ----------


def test_login_returns_access_token_and_secure_cookies(client, tenant, db):
    user = make_user(db, tenant)
    response = login(client, tenant, user)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["token_type"] == "bearer"
    assert body["expires_in"] == get_settings().access_token_minutes * 60
    assert body["user"]["email"] == user.email
    assert "bookings:create" in body["user"]["permissions"]

    cookies = response.headers.get_list("set-cookie")
    refresh_cookie = next(c for c in cookies if c.startswith("refresh_token="))
    csrf_cookie = next(c for c in cookies if c.startswith("csrf_token="))
    assert "HttpOnly" in refresh_cookie
    assert "Path=/api/v1/auth" in refresh_cookie
    assert "samesite=strict" in refresh_cookie.lower()
    assert "HttpOnly" not in csrf_cookie
    assert body["access_token"] not in refresh_cookie


def test_login_wrong_password_and_unknown_email_look_the_same(client, tenant, db):
    user = make_user(db, tenant)
    wrong_password = login(client, tenant, user, password="Wrong-Password-1")
    unknown = client.post(
        LOGIN,
        json={"tenant_slug": tenant.slug, "email": "ghost@example.com", "password": "Whatever-123"},
    )
    assert wrong_password.status_code == unknown.status_code == 401
    assert wrong_password.json()["error"]["message"] == unknown.json()["error"]["message"]


def test_failed_login_is_audited(client, tenant, db):
    user = make_user(db, tenant)
    login(client, tenant, user, password="Wrong-Password-1")
    actions = db.scalars(select(AuditLog.action).where(AuditLog.entity_id == str(user.id))).all()
    assert "auth.login_failed" in actions


def test_login_is_scoped_to_the_tenant(client, tenant, db):
    other = make_tenant(db, "other-uni")
    user = make_user(db, tenant)
    response = client.post(
        LOGIN, json={"tenant_slug": other.slug, "email": user.email, "password": DEFAULT_PASSWORD}
    )
    assert response.status_code == 401


def test_login_email_is_case_insensitive(client, tenant, db):
    user = make_user(db, tenant, email="mixed.case@example.com")
    response = client.post(
        LOGIN,
        json={
            "tenant_slug": tenant.slug,
            "email": "Mixed.Case@Example.COM",
            "password": DEFAULT_PASSWORD,
        },
    )
    assert response.status_code == 200
    assert response.json()["user"]["id"] == str(user.id)


def test_deactivated_user_cannot_log_in(client, tenant, db):
    user = make_user(db, tenant, is_active=False)
    assert login(client, tenant, user).status_code == 403


# ---------- access tokens ----------


def test_me_requires_a_token(client):
    response = client.get(ME)
    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"


def test_me_with_valid_token(client, tenant, db):
    user = make_user(db, tenant, role="manager")
    response = client.get(ME, headers=auth_headers(client, tenant, user))
    assert response.status_code == 200
    assert response.json()["role"] == "manager"
    assert response.json()["tenant"]["slug"] == tenant.slug


def _token(claims: dict, secret: str | None = None, algorithm: str = "HS256") -> str:
    return jwt.encode(claims, secret or get_settings().jwt_secret, algorithm=algorithm)


def _claims(user, **overrides) -> dict:
    now = datetime.now(UTC)
    claims = {
        "sub": str(user.id),
        "tid": str(user.tenant_id),
        "role": "student",
        "type": "access",
        "iat": now,
        "exp": now + timedelta(minutes=5),
    }
    claims.update(overrides)
    return claims


@pytest.mark.parametrize(
    "make_token",
    [
        lambda u: "not-a-jwt",
        lambda u: _token(_claims(u, exp=datetime.now(UTC) - timedelta(seconds=1))),
        lambda u: _token(_claims(u), secret="a-different-secret-that-is-long-enough-123"),
        lambda u: _token(_claims(u, type="refresh")),
        lambda u: _token(_claims(u, tid=str(uuid.uuid4()))),
        lambda u: _token(_claims(u, sub=str(uuid.uuid4()))),
        lambda u: _token({k: v for k, v in _claims(u).items() if k != "exp"}),
        lambda u: jwt.encode(_claims(u), key=None, algorithm="none"),
    ],
    ids=[
        "garbage",
        "expired",
        "wrong-secret",
        "wrong-type",
        "wrong-tenant",
        "unknown-user",
        "no-expiry",
        "alg-none",
    ],
)
def test_bad_access_tokens_are_rejected(client, tenant, db, make_token):
    user = make_user(db, tenant)
    response = client.get(ME, headers={"Authorization": f"Bearer {make_token(user)}"})
    assert response.status_code == 401


def test_deactivation_takes_effect_immediately(client, tenant, db):
    user = make_user(db, tenant)
    headers = auth_headers(client, tenant, user)
    user.is_active = False
    db.commit()
    assert client.get(ME, headers=headers).status_code == 401


def test_access_token_contains_no_secrets(tenant, db):
    user = make_user(db, tenant)
    token = create_access_token(user.id, user.tenant_id, "student")
    payload = jwt.decode(token, options={"verify_signature": False})
    assert set(payload) == {"sub", "tid", "role", "type", "iat", "exp"}


# ---------- refresh rotation ----------


def test_refresh_rotates_the_token(client, tenant, db):
    user = make_user(db, tenant)
    login(client, tenant, user)
    first = client.cookies.get("refresh_token")

    response = client.post(REFRESH, headers=csrf_headers(client))
    assert response.status_code == 200, response.text
    assert response.json()["access_token"]
    second = client.cookies.get("refresh_token")
    assert second and second != first

    old_row = db.scalars(
        select(RefreshToken).where(RefreshToken.token_hash == hash_token(first))
    ).one()
    new_row = db.scalars(
        select(RefreshToken).where(RefreshToken.token_hash == hash_token(second))
    ).one()
    assert old_row.revoked_at is not None
    assert old_row.replaced_by_id == new_row.id
    assert old_row.family_id == new_row.family_id


def test_refresh_token_is_stored_only_as_a_hash(client, tenant, db):
    user = make_user(db, tenant)
    login(client, tenant, user)
    plain = client.cookies.get("refresh_token")
    hashes = db.scalars(select(RefreshToken.token_hash)).all()
    assert plain not in hashes
    assert hash_token(plain) in hashes


def test_refresh_requires_csrf_header(client, tenant, db):
    user = make_user(db, tenant)
    login(client, tenant, user)
    assert client.post(REFRESH).status_code == 403
    assert client.post(REFRESH, headers={"X-CSRF-Token": "wrong"}).status_code == 403


def test_refresh_without_cookie_fails(client, tenant, db):
    response = client.post(REFRESH, headers={"Cookie": "csrf_token=abc", "X-CSRF-Token": "abc"})
    assert response.status_code == 401


def test_reusing_an_old_refresh_token_revokes_the_whole_family(client, tenant, db):
    user = make_user(db, tenant)
    login(client, tenant, user)
    stolen = client.cookies.get("refresh_token")
    csrf = client.cookies.get("csrf_token")

    assert client.post(REFRESH, headers=csrf_headers(client)).status_code == 200
    assert replay_refresh(stolen, csrf).status_code == 401

    # The legitimate user's newer token is now dead too: both must log in again.
    assert client.post(REFRESH, headers=csrf_headers(client)).status_code == 401
    actions = db.scalars(select(AuditLog.action)).all()
    assert "auth.refresh_token_reuse_detected" in actions


def test_expired_refresh_token_is_rejected(client, tenant, db):
    user = make_user(db, tenant)
    login(client, tenant, user)
    row = db.scalars(select(RefreshToken)).one()
    row.expires_at = datetime.now(UTC) - timedelta(seconds=1)
    db.commit()
    assert client.post(REFRESH, headers=csrf_headers(client)).status_code == 401


def test_refresh_fails_for_deactivated_user(client, tenant, db):
    user = make_user(db, tenant)
    login(client, tenant, user)
    user.is_active = False
    db.commit()
    assert client.post(REFRESH, headers=csrf_headers(client)).status_code == 401


# ---------- logout ----------


def test_logout_revokes_the_session_and_clears_cookies(client, tenant, db):
    user = make_user(db, tenant)
    login(client, tenant, user)
    token = client.cookies.get("refresh_token")
    csrf = client.cookies.get("csrf_token")

    response = client.post(LOGOUT, headers=csrf_headers(client))
    assert response.status_code == 204
    assert any(
        "refresh_token=" in c and "Max-Age=0" in c for c in response.headers.get_list("set-cookie")
    )
    assert replay_refresh(token, csrf).status_code == 401


def test_logout_requires_csrf(client, tenant, db):
    user = make_user(db, tenant)
    login(client, tenant, user)
    assert client.post(LOGOUT).status_code == 403


# ---------- rate limiting ----------


def test_login_is_rate_limited(client, tenant, db, monkeypatch):
    import app.core.rate_limit as rate_limit

    # Freeze the clock so all attempts fall in the same one-minute window.
    monkeypatch.setattr(rate_limit, "_now", lambda: 1_800_000_000.0)
    user = make_user(db, tenant)
    limit = get_settings().login_rate_limit
    for _ in range(limit):
        assert login(client, tenant, user, password="Wrong-Password-1").status_code == 401
    blocked = login(client, tenant, user)
    assert blocked.status_code == 429
    assert int(blocked.headers["Retry-After"]) >= 1
    assert blocked.json()["error"]["code"] == "rate_limited"


def test_rate_limiter_fails_open_when_redis_is_down(client, tenant, db, monkeypatch):
    from redis.exceptions import ConnectionError as RedisConnectionError

    import app.core.rate_limit as rate_limit

    def broken(*args, **kwargs):
        raise RedisConnectionError("down")

    monkeypatch.setattr(rate_limit, "hit", broken)
    user = make_user(db, tenant)
    assert login(client, tenant, user).status_code == 200


def test_public_tenant_list(client, db):
    make_tenant(db, "visible")
    hidden = make_tenant(db, "hidden")
    hidden.is_active = False
    db.commit()
    slugs = [t["slug"] for t in client.get("/api/v1/tenants/public").json()]
    assert "visible" in slugs and "hidden" not in slugs
