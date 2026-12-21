"""Find and check the Redis address, and connect to it. The address is never shown."""

from __future__ import annotations

import os
from typing import Any
from urllib.parse import urlsplit

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


def redis_address() -> str | None:
    """REDIS_URL, or the same name with the prefix that the Vercel integration was given."""
    if os.getenv("VERCEL_ENV") == "preview":
        # Preview and production may inherit the same integration. Never share visitor state.
        return None
    return os.getenv("REDIS_URL") or next((value for name, value in sorted(os.environ.items()) if name.endswith("_REDIS_URL") and value), None)


def problem(url: str) -> str | None:
    """Why an address may not be used."""
    parts = urlsplit(url)
    if parts.scheme not in ("redis", "rediss"):
        return "The Redis address is not valid."
    if parts.scheme == "redis" and parts.hostname not in LOCAL_HOSTS and os.getenv("HYDROSHIELD_ALLOW_PLAIN_REDIS") != "1":
        return "The Redis connection is not encrypted, so it is not used. Use a plan with TLS, or allow it with HYDROSHIELD_ALLOW_PLAIN_REDIS=1."
    return None


def connect(url: str, connections: int) -> tuple[Any, tuple[type[Exception], ...]]:
    """A client with a small pool, and the errors it can raise."""
    import redis
    from redis.backoff import ExponentialBackoff
    from redis.retry import Retry

    pool = redis.BlockingConnectionPool.from_url(
        url, max_connections=connections, timeout=5, socket_timeout=4, socket_connect_timeout=4, health_check_interval=30,
        retry=Retry(ExponentialBackoff(cap=1, base=0.1), 2), retry_on_error=[redis.ConnectionError, redis.TimeoutError])
    return redis.Redis(connection_pool=pool), (redis.RedisError, OSError)
