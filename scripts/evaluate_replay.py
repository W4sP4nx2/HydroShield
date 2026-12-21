"""Run reference and Rust paths on identical evidence, then publish local timing and parity checks."""

import argparse
from datetime import UTC, datetime, timedelta
import gc
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import sys
from tempfile import NamedTemporaryFile
from time import perf_counter_ns
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from hydroshield.evaluation import replay_report, replay_worker  # noqa: E402
from hydroshield.evaluation.buoy_windows import buoy_windows  # noqa: E402
from hydroshield.evaluation.intake_capture import ReplayCapture  # noqa: E402
from hydroshield.evaluation.intake_replay_inputs import IntakeReplayInput  # noqa: E402
from hydroshield.evaluation.turbidity_replay import replay_sensor  # noqa: E402


def fixture(count):
    data = json.loads((ROOT / "configs/mt_crosby_hydroshield.synthetic.json").read_bytes())
    start = datetime(2024, 2, 1, tzinfo=UTC)
    end = start + timedelta(minutes=count)
    data.update(
        local_timezone="UTC",
        observation_end=end,
        verified_events=[],
        acknowledgement_entries=[],
        adjudicated_reviews=None,
        schedule=dict(start=start, end=end, interval_seconds=60),
        eligible_local_days=[start.date() + timedelta(days=i) for i in range((count + 1439) // 1440)],
    )
    data["rule"].update(threshold=30.0, comparison=">", consecutive_readings=2, minimum_duration_seconds=0)
    rows = []
    for i in range(count):
        stamp = start + timedelta(minutes=i)
        row = dict(
            point_id=data["point_id"],
            unit="NTU",
            observed_at=stamp,
            ingested_at=stamp + timedelta(seconds=85 if i % 17 == 0 else 10),
            quality="suspect" if i % 97 == 0 else "usable",
            value=35.0 if i % 31 < 6 else 30.0,
        )
        rows.append(row)
        if i % 113 == 0:
            rows.append(dict(row, ingested_at=stamp + timedelta(seconds=135), value=29.0))
    data["readings"] = rows
    return IntakeReplayInput.model_validate(data)


def capture(study):
    runner = ReplayCapture(study, "performance-replay")
    runner.advance(study.observation_end)
    return runner.finish()


def digest(result):
    return sha256(json.dumps(result, sort_keys=True, default=str, allow_nan=False).encode()).hexdigest()


def workloads(data_root):
    study = fixture(replay_report.WORKLOADS["capture"][0])
    yield "capture", lambda: capture(study), lambda receipt: receipt["receipt_sha256"]
    start = datetime(2025, 1, 1, tzinfo=UTC)
    step = timedelta(minutes=1)
    size = replay_report.WORKLOADS["windows"][0]
    rows = {
        start + i * step: [("usable" if i % 509 else "suspect", 31.0 if i % 149 < 80 else 30.0)]
        for i in range(size)
        if i % 317
    }

    def scan():
        return replay_sensor(
            rows,
            start=start,
            end=start + size * step,
            step=step,
            required_readings=60,
            threshold=30.0,
            inclusive=False,
        )

    yield "windows", scan, lambda sensor: digest(sensor.summary())
    yield "buoy", lambda: buoy_windows(data_root), digest


def run(data_root, repeats):
    if not replay_worker.available():
        raise SystemExit("Build the pinned worker with scripts/build_replay.py first.")
    report = {
        "schema": 1,
        "revision": replay_report.revision(),
        "worker": replay_worker.fingerprint(),
        "platform": platform.system(),
        "machine": platform.machine(),
        "python": platform.python_version(),
        "repeats": repeats,
        "results": {},
    }
    for name, function, identity in workloads(data_root):
        row = report["results"][name] = {
            "size": replay_report.WORKLOADS[name][0],
            "python_ns": [],
            "rust_ns": [],
            "digests": [],
        }
        for iteration in range(repeats + 1):
            order = ("python", "rust") if iteration % 2 else ("rust", "python")
            for engine in order:
                with patch.dict(os.environ, HYDROSHIELD_REPLAY_ENGINE=engine):
                    gc.collect()
                    before = perf_counter_ns()
                    result = function()
                    elapsed = perf_counter_ns() - before
                    if iteration:  # Discard a warm-up from each path.
                        row[engine + "_ns"].append(elapsed)
                        row["digests"].append(identity(result))
                    del result
        print(name, "measured", flush=True)
    report["finished"] = datetime.now(UTC).isoformat()
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path, required=True)
    parser.add_argument("--repeats", default=7, type=int, choices=range(5, 32))
    args = parser.parse_args()
    report = run(args.data_root, args.repeats)
    summary = replay_report.summarize(report)
    text = json.dumps({**report, "summary": summary}, indent=2, allow_nan=False) + "\n"
    path = ROOT / "runs" / datetime.now(UTC).strftime("replay-%Y%m%dT%H%M%S%fZ.json")
    path.parent.mkdir(exist_ok=True)
    with path.open("x") as saved:
        saved.write(text)
    with NamedTemporaryFile(mode="w", dir=replay_worker.TARGET, delete=False) as file:
        file.write(text)
    Path(file.name).replace(replay_report.LATEST)
    print(path.relative_to(ROOT))
    for row in summary["rows"]:
        print(
            row["name"],
            row["python"],
            "ms ->",
            row["rust"],
            "ms",
            row["speedup"],
            "x",
            "parity",
            row["parity"],
            "PASS" if row["passed"] else "FAIL",
        )
    return 0 if summary["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
