"""Fixed-window rate limiting with Redis.

Each key (e.g. "login:ip:1.2.3.4") gets a counter per time window. INCR is
atomic in Redis, so several API processes share one correct count.

If Redis is down we let the request through and log a warning ("fail open"):
a broken cache should not lock every user out of logging in. This trade-off is
explained in docs/learning/phase-3.md.
"""

import logging
import time

from redis.exceptions import RedisError

from app.core.config import get_settings
from app.core.errors import RateLimited
from app.core.redis import get_redis

logger = logging.getLogger(__name__)

# The clock, as a module attribute so tests can freeze it inside one window.
_now = time.time


def hit(key: str, limit: int, window_seconds: int) -> tuple[bool, int]:
    """Count one request for `key`. Returns (allowed, seconds until the window resets)."""
    now = _now()
    window_index = int(now // window_seconds)
    redis_key = f"rl:{key}:{window_index}"
    pipe = get_redis().pipeline()
    pipe.incr(redis_key)
    pipe.expire(redis_key, window_seconds + 1)
    count, _ = pipe.execute()
    retry_after = max(1, int(window_seconds - (now % window_seconds)))
    return count <= limit, retry_after


def enforce_rate_limit(key: str, limit: int, window_seconds: int) -> None:
    if not get_settings().rate_limit_enabled:
        return
    try:
        allowed, retry_after = hit(key, limit, window_seconds)
    except RedisError:
        logger.warning("Rate limiter unavailable (Redis error); allowing request for %s", key)
        return
    if not allowed:
        raise RateLimited(
            "Too many requests. Please wait and try again.",
            headers={"Retry-After": str(retry_after)},
        )
