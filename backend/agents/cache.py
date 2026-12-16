"""One small cache with three limits: how many items, how many bytes and how long."""

from __future__ import annotations

from collections import OrderedDict
from collections.abc import Callable, Hashable, Mapping, Sequence
from threading import Lock
from time import monotonic
from typing import Any

from langgraph.cache.base import BaseCache, FullKey, Namespace


class BoundedCache:
    """Least recently used items leave first. Nothing is written to disk."""

    def __init__(self, items: int, max_bytes: int, seconds: float, clock: Callable[[], float] = monotonic) -> None:
        self._limits, self._seconds, self._clock = (items, max_bytes), seconds, clock
        self._items: OrderedDict[Hashable, tuple[float, int, Any]] = OrderedDict()
        self._bytes, self._lock = 0, Lock()
        self.hits = self.misses = 0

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
                self.misses += 1
                return None
            self.hits += 1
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


class ToolCache(BaseCache):
    """LangGraph's cache interface with a size limit. Its own in-memory cache has none."""

    def __init__(self, items: int = 64, max_bytes: int = 1_000_000, seconds: int = 600) -> None:
        super().__init__()
        self.kept = BoundedCache(items, max_bytes, seconds)

    def get(self, keys: Sequence[FullKey]) -> dict[FullKey, Any]:
        found = {key: self.kept.get(key) for key in keys}
        return {key: self.serde.loads_typed(value) for key, value in found.items() if value is not None}

    def set(self, pairs: Mapping[FullKey, tuple[Any, int | None]]) -> None:
        for key, (value, _) in pairs.items():  # One lifetime for every item.
            kind, data = self.serde.dumps_typed(value)
            self.kept.put(key, (kind, data), len(data))

    def clear(self, namespaces: Sequence[Namespace] | None = None) -> None:
        self.kept.drop(lambda key: namespaces is None or key[0] in namespaces)

    async def aget(self, keys: Sequence[FullKey]) -> dict[FullKey, Any]:
        return self.get(keys)

    async def aset(self, pairs: Mapping[FullKey, tuple[Any, int | None]]) -> None:
        self.set(pairs)

    async def aclear(self, namespaces: Sequence[Namespace] | None = None) -> None:
        self.clear(namespaces)

    def remember(self, namespace: str, key: str, work: Callable[[], Any], keep: Callable[[Any], bool] = lambda value: True) -> Any:
        """Run `work` once for the same key. Only for tools whose answer depends on the key alone."""
        name = ((namespace,), key)
        if name in (found := self.get([name])):
            return found[name]
        value = work()
        if keep(value):
            self.set({name: (value, None)})
        return value
