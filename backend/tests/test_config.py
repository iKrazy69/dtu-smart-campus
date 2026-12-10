import pytest
from pydantic import ValidationError

from app.core.config import DEV_JWT_SECRET, Settings


def test_production_refuses_the_development_jwt_secret():
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None, environment="production", jwt_secret=DEV_JWT_SECRET, cookie_secure=True
        )


def test_production_refuses_a_short_jwt_secret():
    with pytest.raises(ValidationError):
        Settings(_env_file=None, environment="production", jwt_secret="short", cookie_secure=True)


def test_production_refuses_insecure_cookies():
    with pytest.raises(ValidationError):
        Settings(_env_file=None, environment="production", jwt_secret="x" * 40, cookie_secure=False)


def test_production_accepts_safe_settings():
    settings = Settings(
        _env_file=None, environment="production", jwt_secret="x" * 40, cookie_secure=True
    )
    assert settings.is_production


def test_cors_origins_are_split_on_commas():
    settings = Settings(_env_file=None, cors_origins="http://a.test, http://b.test,")
    assert settings.cors_origin_list == ["http://a.test", "http://b.test"]
