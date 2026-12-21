"""Strict opt-in for the replicated profile. Never fall back to a process-local store."""
import os
from functools import lru_cache
from urllib.parse import urlsplit

from .redis_link import connect, problem
from .roles import tenant


def enabled() -> bool:
    return os.getenv("HYDROSHIELD_CLUSTER") == "1"


@lru_cache(maxsize=4)
def _redis(url: str):
    if not url or problem(url):
        raise RuntimeError("A shared Redis connection is required")
    return connect(url, 16)[0]


def cache():
    return _redis(os.environ["REDIS_URL"])


def prefix() -> str:
    return f"hydroshield:{tenant()}:cluster:"


def allowed_hosts():
    hosts = ["127.0.0.1", "localhost"]
    if enabled() and (origin := os.getenv("HYDROSHIELD_STAGING_ORIGIN")):
        parts = urlsplit(origin)
        if (not parts.hostname or "*" in parts.hostname or origin != "https://" + parts.hostname
                or len(os.getenv("HYDROSHIELD_STAGING_KEY", "")) < 32):
            raise RuntimeError("Staging requires one HTTPS host and independent admission")
        hosts.append(parts.hostname)
    return hosts


def validate(*, agent=False):
    if not enabled():
        raise RuntimeError("Replicated profile required")
    keys = ("JWT_SECRET", "PROXY_KEY") if agent else ("JWT_SECRET", "ROUTING_KEY", "PROXY_KEY", "MCP_KEY")
    for key in keys:
        if len(os.getenv(f"HYDROSHIELD_{key}", "")) < 32:
            raise RuntimeError(f"Missing shared {key}")
    if not os.environ.get("DATABASE_URL"):
        raise RuntimeError("PostgreSQL required")
    cache().ping()
