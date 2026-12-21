"""Shared real-time snapshots. Rust runs outside the HTTP request path, including during source delays."""
import asyncio
import json
from hashlib import sha256
import logging
from pathlib import Path
import time

import httpx
from redis.exceptions import RedisError

from hydroshield import cluster
from . import river_climate
from .river_engine import CRATE, Engine
from .river_feed import fetch

LOG = logging.getLogger(__name__)
POLL_SECONDS = 300
MODES = ("public", "demo", "gap")


def benchmark():
    try:
        report = json.loads(Path(__file__).with_name("river_benchmark.json").read_text())
        if report["weights"] == sha256((CRATE / "src/weights.rs").read_bytes()).hexdigest():
            return {k: report[k] for k in ("year", "possible", "all", "wet")}
    except (OSError, KeyError, ValueError):
        pass
    return None


def prefix():
    return cluster.prefix() + "river:v2:"


def current(mode):
    cache, base = cluster.cache(), prefix()
    with cache.pipeline() as pipe:
        _, raw, heartbeat = pipe.set(base + "watch:" + mode, "1", ex=60).get(base + mode).get(base + "alive").execute()
    if not heartbeat:
        return {"status": "offline", "mode": mode}
    if raw is None:
        return {"status": "loading", "mode": mode}
    return json.loads(raw)


async def acquire():
    try:
        return await asyncio.wait_for(fetch(), timeout=35)
    except (httpx.HTTPError, TimeoutError, TypeError, KeyError, ValueError, OverflowError, RecursionError):
        return None


class Publisher:
    def __init__(self, cache, engine, source=acquire, climate=None):
        self.cache, self.engine, self.source = cache, engine, source
        self.base = prefix()
        self.trace = self.pending = None
        self.next_fetch = 0
        self.last_tick = -1
        self.climate = climate
        self.index = self.reading = None
        self.next_index = 0
        self.report = benchmark()

    def publish(self, mode, result):
        if mode == "public" and self.climate:
            result = dict(result, seasons=self.index, checking_index=self.reading is not None)
        self.cache.set(self.base + mode, json.dumps({"mode": mode, **result}, separators=(",", ":")), ex=12)

    async def public(self, now):
        loaded = False
        if self.pending and self.pending.done():
            self.trace = self.pending.result()
            self.pending = None
            self.next_fetch = now + (POLL_SECONDS if self.trace else 60)
            loaded = True
        if self.pending is None and now >= self.next_fetch:
            self.pending = asyncio.create_task(self.source())
        if self.trace is None:
            self.publish("public", {"status": "loading" if self.pending else "unavailable"})
            return
        trace = self.trace
        age = now - trace.observed
        if age < 0 or age > 172800:
            self.trace = None
            self.publish("public", {"status": "unavailable"})
            return
        snap = await self.engine.read(trace.frame(now) if loaded else f"AGE {age}")
        if tuple(snap.history) != trace.points:
            raise ValueError("Mismatched river observations")
        data = snap.model_dump()
        data.update(observed=trace.observed, checked=trace.checked, quality=trace.quality,
                    history=[[offset, trace.level + mm] for offset, mm in snap.history])
        if snap.rain_6h is not None:
            data["rain_end"] = trace.observed + trace.rain[-1][0]
        if self.report:
            data["benchmark"] = self.report
        if snap.forecast:
            data["forecast"] = [trace.level + delta for delta in snap.forecast]
        self.publish("public", data)

    async def update(self, now):
        wants = self.cache.mget([self.base + "watch:" + mode for mode in MODES])
        tick = now // 3
        if tick != self.last_tick:
            for mode, active in zip(MODES[1:], wants[1:]):
                if active:
                    snap = await self.engine.read(f"{mode.upper()} {tick % 48}")
                    self.publish(mode, dict(snap.model_dump(), tick=tick))
            self.last_tick = tick
        if self.reading and self.reading.done():
            self.index = self.reading.result()
            self.next_index = now + (21600 if self.index else 300)
            self.reading = None
        if wants[0] and self.climate and not self.reading and now >= self.next_index:
            self.reading = asyncio.create_task(self.climate())
        if wants[0] or self.pending:
            await self.public(now)
        self.cache.set(self.base + "alive", "1", ex=8)


async def monitor():
    cache = cluster.cache()
    async with Engine() as engine:
        service = Publisher(cache, engine, climate=river_climate.fetch)
        try:
            while True:
                await service.update(int(time.time()))
                await asyncio.sleep(1)
        finally:
            tasks = [task for task in (service.pending, service.reading) if task]
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)


def supervise():
    while True:
        try:
            asyncio.run(monitor())
        except (OSError, RedisError, RuntimeError, ValueError, TimeoutError) as error:
            LOG.warning("River monitor unavailable (%s)", type(error).__name__)
            time.sleep(10)
