from sqlalchemy import select

from app import cli
from app.core.security import verify_password
from app.models import BookingPolicy, Tenant, User


def test_create_tenant_and_admin(db, monkeypatch, capsys):
    assert cli.main(["create-tenant", "--name", "Test Uni", "--slug", "test-uni"]) == 0
    tenant = db.scalars(select(Tenant).where(Tenant.slug == "test-uni")).one()
    assert db.get(BookingPolicy, tenant.id) is not None
    assert cli.main(["create-tenant", "--name", "Again", "--slug", "test-uni"]) == 1

    monkeypatch.setattr(cli.getpass, "getpass", lambda prompt="": "Very-Secret-123")
    code = cli.main(
        ["create-user", "--tenant", "test-uni", "--email", "Boss@Uni.EDU", "--name", "Boss"]
    )
    assert code == 0
    user = db.scalars(select(User).where(User.email == "boss@uni.edu")).one()
    assert user.role.name == "admin"
    assert verify_password("Very-Secret-123", user.password_hash)
    assert "Very-Secret-123" not in capsys.readouterr().out


def test_bad_time_zone_and_unknown_tenant(db):
    assert cli.main(["create-tenant", "--name", "X", "--slug", "x", "--timezone", "Mars/Base"]) == 1
    assert cli.main(["create-user", "--tenant", "nope", "--email", "a@b.c", "--name", "A"]) == 1
