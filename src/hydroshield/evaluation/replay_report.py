"""Local comparison receipt. Derive all pass/fail states again before display."""

from datetime import UTC, datetime
from hashlib import sha256
import json
from math import ceil
from pathlib import Path
from statistics import median

from . import replay_worker as worker

LATEST = worker.TARGET / "evaluation.json"
# Workload sizes, local engineering targets and retained reference checksums.
# These are not operational service objectives.
WORKLOADS = {
    "capture": (2048, 5.0, "544960373e852f9638ee472a91e1dad08d4a0d33e20529dcb04ac1e85eab67b4"),
    "windows": (65536, 1.05, None),
    "buoy": (68158, 1.0, "ce0ad874fe61708484561ffa4b781b163d83b0f4647c699deee0642211891d2e"),
}


def revision() -> str:
    root = Path(__file__).parent
    paths = [
        root / (name + ".py")
        for name in (
            "replay_worker",
            "replay_report",
            "intake_capture",
            "turbidity_replay",
            "intake_replay",
            "intake_replay_inputs",
            "buoy_windows",
            "intake_comparison",
            "intake_arrival",
        )
    ]
    paths += [
        worker.ROOT / path
        for path in (
            "src/hydroshield/cli/replay_intake.py",
            "src/hydroshield/research_runs.py",
            "scripts/evaluate_replay.py",
            "configs/mt_crosby_hydroshield.synthetic.json",
        )
    ]
    return sha256(b"\0".join(p.read_bytes() for p in paths)).hexdigest()


def summarize(report: dict) -> dict:
    if (
        not isinstance(report, dict)
        or report["schema"] != 1
        or report["revision"] != revision()
        or report["worker"] != worker.fingerprint()
    ):
        raise ValueError("Rebuild or rerun this evaluation")
    when = datetime.fromisoformat(report["finished"])
    n = report["repeats"]
    if when.tzinfo != UTC or type(n) is not int or not 5 <= n <= 31:
        raise ValueError("Invalid evaluation date or sample count")
    if not isinstance(report["results"], dict) or set(report["results"]) != WORKLOADS.keys():
        raise ValueError("All required workloads must be present")
    rows = []
    for name, (size, target, expected) in WORKLOADS.items():
        result = report["results"][name]
        if result["size"] != size:
            raise ValueError("Unexpected workload")
        times = {}
        for engine in ("python", "rust"):
            series = result[engine + "_ns"]
            if (
                not isinstance(series, list)
                or len(series) != n
                or any(type(t) is not int or not 0 < t < 10**12 for t in series)
            ):
                raise ValueError("Invalid samples")
            times[engine] = median(series) / 1e6
            times[engine + "_p95"] = sorted(series)[ceil(n * 0.95) - 1] / 1e6
        hashes = result["digests"]
        if (
            not isinstance(hashes, list)
            or len(hashes) != n * 2
            or any(
                not isinstance(value, str) or len(value) != 64 or len(bytes.fromhex(value)) != 32
                for value in hashes
            )
        ):
            raise ValueError("Invalid output identities")
        parity = len(set(hashes)) == 1 and (expected is None or hashes[0] == expected)
        ratio = times["python"] / times["rust"]
        rows.append(
            {
                "name": name,
                "size": size,
                "target": target,
                "parity": parity,
                "passed": parity and ratio >= target,
                "speedup": round(ratio, 3),
                **{k: round(v, 3) for k, v in times.items()},
            }
        )
    return {
        "rows": rows,
        "repeats": n,
        "finished": when.isoformat(),
        "passed": all(row["passed"] for row in rows),
    }


def status() -> dict:
    engine = worker.mode()
    ready = worker.available()
    result = {
        "mode": engine,
        "available": ready,
        "version": worker.pinned_version() if ready else None,
        "report": None,
    }
    if ready:
        try:
            if LATEST.stat().st_size < 128_000:
                result["report"] = summarize(json.loads(LATEST.read_text()))
        except (OSError, KeyError, TypeError, ValueError, OverflowError, RecursionError):
            pass
    return result
