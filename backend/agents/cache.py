"""One small cache with three limits: how many items, how many bytes and how long."""

from __future__ import annotations

from collections import OrderedDict
from collections.abc import Callable, Hashable
from threading import Lock
from time import monotonic
from typing import Any


class BoundedCache:
    """Least recently used items leave first. Nothing is written to disk."""

    def __init__(self, items: int, max_bytes: int, seconds: float, clock: Callable[[], float] = monotonic) -> None:
        self._limits, self._seconds, self._clock = (items, max_bytes), seconds, clock
        self._items: OrderedDict[Hashable, tuple[float, int, Any]] = OrderedDict()
        self._bytes, self._lock = 0, Lock()

    def _remove(self, key: Hashable) -> None:
        self._bytes -= self._items.pop(key)[1]

    def _expire(self) -> None:
        now = self._clock()
        for key in [key for key, (until, _, _) in self._items.items() if until <= now]:
            self._remove(key)

    def get(self, key: Hashable) -> Any | None:
        with self._lock:
            self._expire()
            if key not in self._items:
                return None
            self._items.move_to_end(key)
            return self._items[key][2]

    def put(self, key: Hashable, value: Any, size: int) -> None:
        with self._lock:
            self._expire()
            if key in self._items:
                self._remove(key)
            if size > self._limits[1]:
                return
            self._items[key] = (self._clock() + self._seconds, size, value)
            self._bytes += size
            while len(self._items) > self._limits[0] or self._bytes > self._limits[1]:
                self._remove(next(iter(self._items)))

    def drop(self, test: Callable[[Hashable], bool]) -> None:
        with self._lock:
            for key in [key for key in self._items if test(key)]:
                self._remove(key)

    def __len__(self) -> int:
        with self._lock:
            self._expire()
            return len(self._items)
