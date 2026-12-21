"""Limits for each visitor and each tenant on AI requests and decisions. Counted in Redis when copies share it, otherwise here."""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from threading import Lock
from time import time
from typing import Any, NamedTuple

from hydroshield import cluster
from .http_input import RequestError


class Limit(NamedTuple):
    seconds: int
    visitor: int
    tenant: int
    own: str  # What a visitor reads at their own limit.
    shared: str  # What a visitor reads when the whole site is at its limit.


LIMITS = {
    "ai": Limit(3600, 30, 600, "Limit of 30 AI requests an hour reached.", "This site has reached its AI limit for this hour. Try again later."),
    "decision": Limit(60, 20, 200, "Limit of 20 decisions a minute reached. Wait a minute, then try again.",
                      "This site is recording many decisions now. Wait a minute, then try again."),
}


class Limits:
    def __init__(self, tenant: str, redis: Callable[[], tuple[Any, tuple[type[Exception], ...]]] = lambda: (None, ()),
                 now: Callable[[], float] = time) -> None:
        self._tenant, self._redis, self._now, self._lock = tenant, redis, now, Lock()
        self._counts: dict[str, tuple[int, float]] = {}

    def spend(self, kind: str, visitor: str) -> None:
        """Count one request, or refuse it with 429. Other visitors never learn who used the limit up."""
        limit, now = LIMITS[kind], self._now()
        window, left = int(now // limit.seconds), limit.seconds - int(now % limit.seconds)
        mark = hashlib.sha256(visitor.encode()).hexdigest()[:16]
        for who, most, text in ((mark, limit.visitor, limit.own), ("all", limit.tenant, limit.shared)):
            if self._add(f"hydroshield:{self._tenant}:limit:{kind}:{who}:{window}", left, now) > most:
                raise RequestError(429, text, retry_after=left)

    def _add(self, name: str, seconds: int, now: float) -> int:
        client, errors = self._redis()
        if client is not None:
            try:
                with client.pipeline(transaction=True) as batch:
                    batch.incr(name)
                    batch.expire(name, seconds + 1)
                    return batch.execute()[0]
            except errors:
                if cluster.enabled():
                    raise RequestError(503, "Shared request limits are unavailable.") from None
        with self._lock:
            self._counts = {key: item for key, item in self._counts.items() if item[1] > now}
            count = self._counts.get(name, (0, 0.0))[0] + 1
            self._counts[name] = (count, now + seconds)
            return count
