"""Bounded, persistent IPC to the independent local river monitor. The server never builds code."""
import asyncio
from hashlib import sha256
import json
import os
from pathlib import Path
import tomllib

from pydantic import BaseModel, ConfigDict, Field, model_validator
from typing import Literal

ROOT = Path(__file__).resolve().parents[2]
CRATE = ROOT / "src/river-rs"
TARGET = ROOT / "tmp/river-engine"
WORKER = TARGET / "release/hs-river"
MANIFEST = TARGET / "build.json"


def fingerprint():
    sources = [CRATE / path for path in ("Cargo.toml", "Cargo.lock", "rust-toolchain.toml")]
    sources += sorted((CRATE / "src").glob("*.rs"))
    digest = sha256()
    for path in sources:
        digest.update(path.name.encode() + b"\0" + path.read_bytes() + b"\0")
    return {"source": digest.hexdigest(), "binary": sha256(WORKER.read_bytes()).hexdigest(),
            "version": tomllib.loads(sources[2].read_text())["toolchain"]["channel"]}


def available():
    try:
        return (not WORKER.is_symlink() and WORKER.is_file() and os.access(WORKER, os.X_OK)
                and json.loads(MANIFEST.read_text()) == fingerprint())
    except (OSError, KeyError, ValueError):
        return False


class Snapshot(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    version: Literal[2]
    method: Literal["none", "demo", "trend", "level", "rain"]
    rain_6h: int | None = Field(ge=0, le=300000)
    age: int = Field(ge=0)
    step: Literal[300, 3600]
    status: Literal["ready", "stale", "gap", "warming"]
    history: list[tuple[int, int]] = Field(min_length=1, max_length=512)
    trend: int | None
    forecast: tuple[int, int, int] | None
    crossing: int | None = Field(ge=0, le=3)
    scores: tuple[int, int, int]

    @model_validator(mode="after")
    def check(self):
        offsets = [point[0] for point in self.history]
        if offsets[-1] != 0 or offsets[0] < -172800 or offsets != sorted(set(offsets)):
            raise ValueError("Invalid monitor timeline")
        ready = self.status == "ready"
        if ready != (self.forecast is not None) or ready != (self.trend is not None):
            raise ValueError("Invalid forecast state")
        if (self.method == "none") == ready or (ready and (self.method == "demo") != (self.step == 300)):
            raise ValueError("Invalid model selection")
        if self.method == "rain" and self.rain_6h is None or self.step == 300 and self.rain_6h is not None:
            raise ValueError("Invalid rainfall evidence")
        if self.crossing is not None and (self.step != 300 or not ready):
            raise ValueError("Invalid demo threshold")
        if self.age >= 2 * self.step and self.status != "stale":
            raise ValueError("Expired observation")
        if min(self.scores) < 0 or self.scores[0] > len(self.history):
            raise ValueError("Invalid forecast comparison")
        return self


class Energy(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", allow_inf_nan=False)
    status: Literal["matched", "gap", "no_delivery", "unmatched"]
    hours: list[tuple[int, int, int, int]] = Field(max_length=3)
    kwh: int | None = Field(default=None, ge=0)
    m3: int | None = Field(default=None, ge=0)
    peak_kw: int | None = Field(default=None, ge=0)
    ratio: float | None = Field(default=None, ge=0)
    difference_kwh: float | None = None
    change_pct: float | None = None

    @model_validator(mode="after")
    def check(self):
        complete = self.status != "gap"
        if complete != (len(self.hours) == 3) or any(
            complete != (v is not None) for v in (self.kwh, self.m3, self.peak_kw)
        ):
            raise ValueError("Invalid pump totals")
        if bool(self.m3) != (self.ratio is not None) or (self.m3 == 0) != (self.status == "no_delivery"):
            raise ValueError("Invalid volume")
        if any((v is not None) != (self.status == "matched") for v in (self.difference_kwh, self.change_pct)):
            raise ValueError("Invalid reference")
        return self


class Engine:
    async def __aenter__(self):
        if not available():
            raise RuntimeError("Build the pinned river worker first")
        self.process = await asyncio.create_subprocess_exec(
            str(WORKER), cwd=WORKER.parent, env={"LANG": "C"}, limit=32768,
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL)
        return self

    async def __aexit__(self, *args):
        self.process.stdin.close()
        try:
            await asyncio.wait_for(self.process.wait(), 2)
        except TimeoutError:
            self.process.kill()
            await self.process.wait()

    async def _exchange(self, command):
        frame = command.encode("ascii") + b"\n"
        if len(frame) > 16384 or frame.count(b"\n") != 1 or b"\r" in frame:
            raise ValueError("Bad monitor frame")
        async with asyncio.timeout(3):
            self.process.stdin.write(frame)
            await self.process.stdin.drain()
            return await self.process.stdout.readline()

    async def energy(self, hours):
        rows = " ".join(":".join(map(str, hour)) for hour in hours)
        result = Energy.model_validate_json(await self._exchange(f"ENERGY {len(hours)} {rows}"))
        if result.hours != list(hours):
            raise ValueError("Mismatched pump readings")
        return result

    async def read(self, command):
        snapshot = Snapshot.model_validate_json(await self._exchange(command))
        mode, age, *_ = command.split()
        if mode in ("LOAD", "AGE"):
            if snapshot.step != 3600 or snapshot.age != int(age) or snapshot.history[-1][1] != 0:
                raise ValueError("Public trace mismatch")
        elif snapshot.step != 300 or snapshot.age != 0:
            raise ValueError("Synthetic trace mismatch")
        return snapshot
