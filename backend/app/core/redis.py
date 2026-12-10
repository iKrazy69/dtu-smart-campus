"""One shared Redis client for caching and rate limiting.

redis-py keeps its own connection pool, so a single client object is safe to
share between requests and threads. Short timeouts stop a dead Redis from
freezing API requests.
"""

from functools import lru_cache

from redis import Redis

from app.core.config import get_settings


@lru_cache
def get_redis() -> Redis:
    settings = get_settings()
    return Redis.from_url(
        settings.redis_url,
        decode_responses=True,
        socket_timeout=2,
        socket_connect_timeout=2,
    )
