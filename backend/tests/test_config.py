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


def test_app_starts_with_error_monitoring_enabled(monkeypatch):
    """Guards against Sentry SDK option changes breaking startup."""
    import sentry_sdk

    from app.core.config import get_settings
    from app.main import create_app

    monkeypatch.setattr(get_settings(), "sentry_dsn", "https://public@example.invalid/1")
    try:
        assert create_app() is not None
        assert sentry_sdk.get_client().is_active()
    finally:
        # Switch Sentry off again so later tests never try to send anything.
        sentry_sdk.get_client().close(timeout=0)
        sentry_sdk.init()
