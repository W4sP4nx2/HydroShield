"""One local Rust worker shares timestamped station cases across dashboard replicas."""

import asyncio
from hashlib import sha256
import json
import logging
import os
from pathlib import Path
import subprocess
import time

from redis.exceptions import RedisError

from hydroshield import cluster
from .regional_feeds import STATIONS, collect

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "scripts/regional_warning.rs"
WORKER = ROOT / "tmp/regional-warning/hs-regional"
INTERVAL = 300
CADENCE = {"br": 300, "th": 3600, "bkk": 600}
LOG = logging.getLogger(__name__)


def prefix():
    return cluster.prefix() + "regional:1:"


def fingerprint(binary):
    return dict(
        source=sha256(SOURCE.read_bytes()).hexdigest(),
        binary=sha256(binary.read_bytes()).hexdigest(),
    )


def verified():
    try:
        pin = WORKER.with_name("build.json")
        return not WORKER.is_symlink() and json.loads(pin.read_text()) == fingerprint(
            WORKER
        )
    except (OSError, ValueError):
        return False


def native(case, meta, now):
    level = case.get("level", {})
    rain = case.get("rain", {})
    # Missing instruments always carry a negative age. The corresponding numeric
    # fields are wire padding and never become observations in the case.
    current = level.get("at", now + 1)
    age = now - current if level.get("ok") else -1
    rain_age = now - rain["at"] if rain.get("ok") else -1
    values = [
        age,
        meta["level_ttl"],
        level.get("mm", 0),
        level.get("ref", 100),
        rain_age,
        meta["rain_ttl"],
        rain.get("centi_mm", 0),
        CADENCE[case["key"]],
    ]
    prior = case["trace"][:-1]
    for _ in range(2):
        stamp, mm = prior.pop() if prior else (current, 0)
        values.extend([current - stamp, mm])
        current = stamp
    result = subprocess.run(
        [str(WORKER)],
        input=" ".join(map(str, values)),
        text=True,
        capture_output=True,
        check=True,
        timeout=2,
        env={"LANG": "C"},
    )
    river, rain, rate = result.stdout.split()
    if river not in ("hold", "rising", "reached", "observe") or rain not in (
        "hold",
        "heavy",
        "observe",
    ):
        raise ValueError("Unexpected native output")
    return dict(level=river, rain=rain, rate=None if rate == "-" else int(rate))


def assemble(key, observations, old, now, built):
    case = {"key": key, "checked": now, "trace": []}
    for field in ("rain", "level"):
        previous = old.get(field)
        new = observations.get(field)
        if new and (not previous or new["at"] >= previous["at"]):
            case[field] = {**new, "ok": True}
        elif previous:
            case[field] = {**previous, "ok": False}
    level = case.get("level")
    if level:
        points = (
            dict(old.get("trace", []))
            if old.get("level", {}).get("ref") == level["ref"]
            else {}
        )
        points.update(level.pop("prior", {}))
        points[level["at"]] = level["mm"]
        case["trace"] = sorted(
            (t, v) for t, v in points.items() if level["at"] - 43200 < t <= level["at"]
        )[-144:]
    if built:
        try:
            case["signals"] = native(case, STATIONS[key], now)
        except (OSError, ValueError, subprocess.SubprocessError):
            LOG.warning("Native regional rules unavailable for %s", key)
    return case


def present(case, now):
    """Expire cues even when the producer or a single instrument stops."""
    key = case["key"]
    meta = STATIONS[key]
    signals = case.get("signals", {})
    result = {
        "key": key,
        "station": meta,
        "checked": case["checked"],
        "native": bool(signals),
    }
    for field in ("rain", "level"):
        value = case.get(field)
        state = "missing"
        if value:
            if not 0 <= now - value["at"] < meta[field + "_ttl"]:
                state = "stale"
            elif not value["ok"] or not 0 <= now - case["checked"] < INTERVAL + 90:
                state = "offline"
            else:
                state = "current"
        result[field] = {
            **(value or {}),
            "state": state,
            "signal": signals.get(field, "hold") if state == "current" else "hold",
        }
    result["rate"] = (
        signals.get("rate") if result["level"]["signal"] != "hold" else None
    )
    evidence = {k: result[k] for k in ("key", "rain", "level", "rate", "native")}
    digest = sha256(json.dumps(evidence, sort_keys=True).encode()).hexdigest()
    result["id"] = key.upper() + "-" + digest[:16]
    result["trace"] = case["trace"]
    return result


def refresh(store):
    key = prefix() + "cases"
    old = json.loads(store.get(key) or "{}")
    data = asyncio.run(collect())
    now = int(time.time())
    built = verified()
    if not built:
        LOG.warning("Build the regional Rust worker before checking live readings")
    cases = {k: assemble(k, data[k], old.get(k, {}), now, built) for k in STATIONS}
    store.set(key, json.dumps(cases, allow_nan=False), ex=86400)


def supervise():
    if os.getenv("HYDROSHIELD_STAGING_ORIGIN"):
        return
    while True:
        try:
            store = cluster.cache()
            if store.exists(prefix() + "view") and store.set(
                prefix() + "poll", 1, nx=True, ex=INTERVAL
            ):
                refresh(store)
        except (RedisError, OSError, ValueError, RuntimeError, TypeError, KeyError):
            LOG.warning("Regional refresh unavailable")
        time.sleep(2)
