"""Optional, source-bound Rust accelerator. The dashboard never compiles or installs code."""

from __future__ import annotations

from collections import defaultdict
from hashlib import sha256
import json
import os
from pathlib import Path
from struct import iter_unpack, pack
import subprocess
import tomllib

ROOT = Path(__file__).resolve().parents[3]
CRATE = ROOT / "src/replay-rs"
TARGET = ROOT / "tmp/replay-engine"
WORKER = TARGET / "release" / ("hs-replay.exe" if os.name == "nt" else "hs-replay")
MANIFEST = TARGET / "build.json"
MAGIC = b"HSR1"
MAX_FRAME = 64 * 1024 * 1024
ADD = 1 << 31
TICK = (1 << 32) - 1


def pinned_version() -> str:
    return tomllib.loads((CRATE / "rust-toolchain.toml").read_text())["toolchain"]["channel"]


def fingerprint() -> dict:
    sources = [CRATE / name for name in ("Cargo.toml", "Cargo.lock", "rust-toolchain.toml")]
    sources += sorted((CRATE / "src").glob("*.rs"))
    digest = sha256()
    for path in sources:
        digest.update(path.name.encode() + b"\0" + path.read_bytes() + b"\0")
    return {
        "version": pinned_version(),
        "source": digest.hexdigest(),
        "binary": sha256(WORKER.read_bytes()).hexdigest(),
    }


def available() -> bool:
    try:
        return (
            not WORKER.is_symlink()
            and WORKER.is_file()
            and os.access(WORKER, os.X_OK)
            and json.loads(MANIFEST.read_text()) == fingerprint()
        )
    except (OSError, ValueError, KeyError):
        return False


def mode() -> str:
    engine = os.environ.get("HYDROSHIELD_REPLAY_ENGINE") or "auto"
    if engine not in ("auto", "python", "rust"):
        raise ValueError("HYDROSHIELD_REPLAY_ENGINE must be auto, python or rust")
    return engine


def enabled(large: bool) -> bool:
    engine = mode()
    if engine == "python" or (engine == "auto" and not large):
        return False
    if engine == "auto":
        # A successful build alone does not enable the native path.
        from .replay_report import status

        report = status()["report"]
        return bool(report and report["passed"])
    if available():
        return True
    raise ValueError("Rust replay worker unavailable or stale. Run scripts/build_replay.py.")


def _run(operation: bytes, width: int, data: bytes | bytearray) -> bytes:
    from .replay_contract import Frame

    if type(width) is not int or not 0 < width < ADD or len(data) + 9 > MAX_FRAME:
        raise ValueError("Replay batch exceeds the Rust worker limit")
    Frame(operation=operation.decode("ascii"), width=width, length=len(data))
    request = MAGIC + operation + pack("<I", width) + data
    try:
        result = subprocess.run(
            [str(WORKER)],
            input=request,
            capture_output=True,
            check=True,
            timeout=15,
            env={"LANG": "C"},
            cwd=WORKER.parent,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError("Rust replay failed. No result was accepted.") from exc
    if not result.stdout.startswith(MAGIC):
        raise ValueError("Unexpected Rust replay response")
    return result.stdout[len(MAGIC) :]


def windows(flags: bytes, width: int) -> bytes:
    result = _run(b"W", width, flags)
    if len(result) != len(flags) - width + 1 or any(code > 3 for code in set(result)):
        raise ValueError("Invalid window result")
    return result


def arrival_plan(study, pending, required, zone, days):
    """Encode simultaneous arrivals together. Conflicting versions permanently invalidate a slot.

    The Rust scan moves forward at eligible ticks only. Store positions privately and expose
    offers only when ReplayCapture.advance reaches that tick. No event or label is encoded.
    """
    schedule, rule = study.schedule, study.rule
    step = schedule.step
    first = {}
    active = set()
    frames = bytearray()
    ticks = []
    stop = 0
    for tick, rows in pending:
        if tick > study.observation_end:
            break
        for row in rows:
            slot = (row.observed_at - schedule.start) // step
            if not 0 <= slot < ADD - 1:
                raise ValueError("Unsupported replay position")
            variant = (row.quality, row.value)
            if slot in first:
                if slot in active and first[slot] != variant:
                    active.remove(slot)
                    frames.extend(pack("<I", slot))
                continue
            first[slot] = variant
            if (
                row.quality == "usable"
                and row.value is not None
                and (row.value > rule.threshold or (rule.comparison == ">=" and row.value == rule.threshold))
            ):
                active.add(slot)
                frames.extend(pack("<I", ADD | slot))
        if tick >= schedule.end or tick.astimezone(zone).date() in days:
            frames.extend(pack("<I", TICK))
            ticks.append(tick)
            stop = len(frames)
    if not ticks:
        return {}
    result = _run(b"A", required, frames[:stop])
    if len(result) % 8 or len(result) > 8 * len(first):
        raise ValueError("Invalid arrival plan length")
    planned = defaultdict(list)
    last = (-1, -1)
    for index, slot in iter_unpack("<II", result):
        if index >= len(ticks) or (index, slot) <= last or slot < required - 1 or slot not in first:
            raise ValueError("Invalid arrival plan position")
        qualified = schedule.start + slot * step
        if qualified > ticks[index]:
            raise ValueError("Invalid arrival plan clock")
        planned[ticks[index]].append(qualified)
        last = (index, slot)
    return dict(planned)
