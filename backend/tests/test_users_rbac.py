"""Role-based access control and tenant isolation on the user endpoints."""

import pytest
from sqlalchemy import select

from app.models import AuditLog, RefreshToken
from tests.factories import DEFAULT_PASSWORD, auth_headers, login, make_tenant, make_user

USERS = "/api/v1/users"


@pytest.fixture
def setup(db, client):
    home = make_tenant(db, "home-uni")
    away = make_tenant(db, "away-uni")
    admin = make_user(db, home, role="admin")
    manager = make_user(db, home, role="manager")
    student = make_user(db, home, role="student")
    away_admin = make_user(db, away, role="admin")
    away_student = make_user(db, away, role="student")
    return {
        "home": home,
        "away": away,
        "admin": admin,
        "manager": manager,
        "student": student,
        "away_admin": away_admin,
        "away_student": away_student,
        "admin_headers": auth_headers(client, home, admin),
    }


@pytest.mark.parametrize("role", ["student", "manager"])
def test_non_admins_cannot_manage_users(client, setup, role):
    headers = auth_headers(client, setup["home"], setup[role])
    assert client.get(USERS, headers=headers).status_code == 403
    create = client.post(
        USERS,
        headers=headers,
        json={"email": "x@example.com", "full_name": "X", "password": "Long-Password-1"},
    )
    assert create.status_code == 403
    patch = client.patch(f"{USERS}/{setup['student'].id}", headers=headers, json={"role": "admin"})
    assert patch.status_code == 403


def test_admin_lists_only_own_tenant(client, setup):
    response = client.get(USERS, headers=setup["admin_headers"])
    assert response.status_code == 200
    ids = {item["id"] for item in response.json()["items"]}
    assert str(setup["student"].id) in ids
    assert str(setup["away_student"].id) not in ids
    assert response.json()["total"] == 3


def test_admin_list_filters(client, setup):
    response = client.get(USERS, headers=setup["admin_headers"], params={"role": "manager"})
    assert [u["id"] for u in response.json()["items"]] == [str(setup["manager"].id)]


def test_admin_search_by_name_or_email(client, setup):
    response = client.get(USERS, headers=setup["admin_headers"], params={"q": "MANAGER"})
    assert [u["id"] for u in response.json()["items"]] == [str(setup["manager"].id)]
    inactive = client.get(USERS, headers=setup["admin_headers"], params={"is_active": False})
    assert inactive.json()["total"] == 0


def test_admin_cannot_create_duplicate_email(client, setup):
    body = {"email": setup["student"].email, "full_name": "Dup", "password": "Long-Password-1"}
    assert client.post(USERS, headers=setup["admin_headers"], json=body).status_code == 409


def test_cross_tenant_user_lookup_returns_404(client, setup):
    url = f"{USERS}/{setup['away_student'].id}"
    assert client.get(url, headers=setup["admin_headers"]).status_code == 404
    patch = client.patch(url, headers=setup["admin_headers"], json={"is_active": False})
    assert patch.status_code == 404


def test_admin_creates_a_manager(client, setup):
    response = client.post(
        USERS,
        headers=setup["admin_headers"],
        json={
            "email": "New.Manager@Example.com",
            "full_name": "New Manager",
            "password": "Long-Password-1",
            "role": "manager",
        },
    )
    assert response.status_code == 201, response.text
    assert response.json()["role"] == "manager"
    assert response.json()["email"] == "new.manager@example.com"


def test_admin_deactivation_revokes_sessions(client, setup, db):
    student = setup["student"]
    student_headers = auth_headers(client, setup["home"], student)
    response = client.patch(
        f"{USERS}/{student.id}", headers=setup["admin_headers"], json={"is_active": False}
    )
    assert response.status_code == 200
    assert response.json()["is_active"] is False
    assert client.get("/api/v1/auth/me", headers=student_headers).status_code == 401
    tokens = db.scalars(select(RefreshToken).where(RefreshToken.user_id == student.id)).all()
    assert tokens and all(t.revoked_at is not None for t in tokens)
    actions = db.scalars(select(AuditLog.action).where(AuditLog.entity_id == str(student.id))).all()
    assert "user.updated" in actions


def test_role_change_applies_on_next_request(client, setup):
    student = setup["student"]
    headers = auth_headers(client, setup["home"], student)
    assert client.get(USERS, headers=headers).status_code == 403
    client.patch(f"{USERS}/{student.id}", headers=setup["admin_headers"], json={"role": "admin"})
    assert client.get(USERS, headers=headers).status_code == 200


def test_admin_cannot_demote_or_deactivate_self(client, setup):
    url = f"{USERS}/{setup['admin'].id}"
    assert (
        client.patch(url, headers=setup["admin_headers"], json={"role": "student"}).status_code
        == 400
    )
    assert (
        client.patch(url, headers=setup["admin_headers"], json={"is_active": False}).status_code
        == 400
    )


def test_user_can_update_own_name_but_not_role(client, setup):
    headers = auth_headers(client, setup["home"], setup["student"])
    ok = client.patch(f"{USERS}/me", headers=headers, json={"full_name": "Renamed"})
    assert ok.status_code == 200 and ok.json()["full_name"] == "Renamed"
    sneaky = client.patch(f"{USERS}/me", headers=headers, json={"full_name": "X", "role": "admin"})
    assert sneaky.status_code == 422


def test_change_password_logs_out_everywhere(client, setup):
    student = setup["student"]
    home = setup["home"]
    headers = auth_headers(client, home, student)
    wrong = client.post(
        f"{USERS}/me/password",
        headers=headers,
        json={"current_password": "nope", "new_password": "Brand-New-Pass-9"},
    )
    assert wrong.status_code == 400
    ok = client.post(
        f"{USERS}/me/password",
        headers=headers,
        json={"current_password": DEFAULT_PASSWORD, "new_password": "Brand-New-Pass-9"},
    )
    assert ok.status_code == 204
    refresh = client.post(
        "/api/v1/auth/refresh", headers={"X-CSRF-Token": client.cookies.get("csrf_token")}
    )
    assert refresh.status_code == 401
    assert login(client, home, student).status_code == 401
    assert login(client, home, student, password="Brand-New-Pass-9").status_code == 200
