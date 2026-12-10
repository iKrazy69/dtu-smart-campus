"""Application settings.

All configuration comes from environment variables (or a local `.env` file in
development). Nothing secret is hard-coded for production: the app refuses to
start in production with the development JWT secret or insecure cookies.
"""

from functools import lru_cache
from typing import Literal

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEV_JWT_SECRET = "dev-only-insecure-jwt-secret-change-me-0123456789"  # noqa: S105


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    environment: Literal["development", "test", "production"] = "development"
    app_name: str = "Smart Campus API"
    log_level: str = "INFO"

    database_url: str = "postgresql+psycopg://smartcampus:smartcampus@localhost:5432/smartcampus"
    db_pool_size: int = 10
    db_max_overflow: int = 20

    redis_url: str = "redis://localhost:6379/0"
    celery_broker_url: str = "redis://localhost:6379/1"
    celery_task_always_eager: bool = False

    # Argon2 cost. The defaults follow argon2-cffi's recommended profile;
    # the test suite lowers them so hashing thousands of passwords stays fast.
    password_hash_time_cost: int = 3
    password_hash_memory_kib: int = 65536

    jwt_secret: str = DEV_JWT_SECRET
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 15
    refresh_token_days: int = 7
    cookie_secure: bool = False

    cors_origins: str = "http://localhost:5173"
    frontend_url: str = "http://localhost:5173"
    max_request_body_bytes: int = 1_048_576
    # Interactive API docs at /docs. Handy in development; can be switched off.
    docs_enabled: bool = True

    rate_limit_enabled: bool = True
    login_rate_limit: int = 10
    login_rate_window_seconds: int = 60
    refresh_rate_limit: int = 30
    refresh_rate_window_seconds: int = 60
    booking_rate_limit: int = 30
    booking_rate_window_seconds: int = 60

    analytics_cache_seconds: int = 60

    email_backend: Literal["console", "smtp"] = "console"
    email_from: str = "Smart Campus <no-reply@example.com>"
    smtp_host: str = "localhost"
    smtp_port: int = 587
    smtp_user: str | None = None
    smtp_password: str | None = None
    smtp_use_tls: bool = True

    sentry_dsn: str | None = None

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @model_validator(mode="after")
    def check_production_safety(self) -> "Settings":
        if self.is_production:
            if self.jwt_secret == DEV_JWT_SECRET or len(self.jwt_secret) < 32:
                raise ValueError(
                    "JWT_SECRET must be set to a random value of at least 32 characters"
                )
            if not self.cookie_secure:
                raise ValueError("COOKIE_SECURE must be true in production (HTTPS only cookies)")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
