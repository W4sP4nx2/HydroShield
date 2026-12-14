"""Validate and replay normalized intake records or the pinned Colmslie snapshot."""

import argparse
import csv
import io
import json
import math
import os
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from hashlib import sha256
from pathlib import Path
from statistics import quantiles
from tempfile import NamedTemporaryFile

from hydroshield.evaluation.intake_replay import evaluate_intake
from hydroshield.evaluation.turbidity_replay import SensorReplay, Slot, collapse_slot, replay_sensor
from hydroshield.evaluation.intake_replay_inputs import IntakeReplayInput

COLMSLIE_SHA256 = "2ab92aee865d4a891fcd0f32b18a38cf3c47bb69d5eae25a353b92231fe1c98a"
BASELINE_START = datetime(2024, 1, 22)
REPLAY_START = datetime(2024, 1, 29)
REPLAY_END = datetime(2024, 2, 5)
WORKLOAD_END = datetime(2024, 3, 4)
COLMSLIE_STEP = timedelta(minutes=10)


def _colmslie_records(
    data: bytes, end: datetime,
) -> tuple[float, int, dict[datetime, list[Slot]]]:
    if sha256(data).hexdigest() != COLMSLIE_SHA256:
        raise ValueError("Colmslie input must match the pinned Queensland CSV snapshot")
    baseline: dict[datetime, list[Slot]] = defaultdict(list)
    replay: dict[datetime, list[Slot]] = defaultdict(list)
    rows = csv.DictReader(io.StringIO(data.decode("utf-8-sig"), newline=""))
    units = next(rows)
    if units["Turbidity"] != "FNU" or units["Timestamp"] != "Units":
        raise ValueError(
            "Colmslie snapshot must retain its units row with turbidity in FNU"
        )
    for row in rows:
        stamp = datetime.fromisoformat(row["Timestamp"])
        if not BASELINE_START <= stamp < end:
            continue
        value = float(row["Turbidity"]) if row["Turbidity"].strip() else None
        quality = (
            "usable"
            if row["Turbidity [quality]"].strip() == "1020"
            and value is not None
            and math.isfinite(value)
            and value >= 0
            else "unknown"
        )
        (baseline if stamp < REPLAY_START else replay)[stamp].append((quality, value))
    calibration = [
        value
        for readings in baseline.values()
        if (value := collapse_slot(readings)[1]) is not None
    ]
    threshold = quantiles(calibration, n=100, method="inclusive")[94]
    return threshold, len(calibration), replay


def colmslie_rehearsal_with_slots(data: bytes) -> tuple[dict, SensorReplay]:
    threshold, calibration_slots, replay = _colmslie_records(data, REPLAY_END)
    sensor = replay_sensor(
        replay,
        start=REPLAY_START,
        end=REPLAY_END,
        step=COLMSLIE_STEP,
        required_readings=2,
        threshold=threshold,
        inclusive=False,
    )
    return {
        "data_class": "public_buoy_rehearsal",
        "site_name": "Queensland buoy (site unconfirmed)",
        "timestamp_basis": "source clock as printed; timezone unconfirmed",
        "schedule": {"start": REPLAY_START, "end": REPLAY_END, "interval_seconds": 600},
        "rule": {
            "unit": "FNU",
            "comparison": ">",
            "threshold": threshold,
            "consecutive_readings": 2,
        },
        "calibration": {
            "start": BASELINE_START,
            "end": REPLAY_START,
            "usable_slots": calibration_slots,
        },
        "sensor_replay": {
            **sensor.summary(),
            "raw_reading_rows": sum(len(rows) for rows in replay.values()),
            "repeated_timestamps": sum(len(rows) > 1 for rows in replay.values()),
        },
        "acknowledgement": None,
        "historical_review_workload": None,
    }, sensor


def colmslie_rehearsal(data: bytes) -> dict:
    report, _ = colmslie_rehearsal_with_slots(data)
    return report


def colmslie_workload(data: bytes) -> dict:
    threshold, calibration_slots, records = _colmslie_records(data, WORKLOAD_END)
    sensor = replay_sensor(
        records,
        start=REPLAY_START,
        end=WORKLOAD_END,
        step=COLMSLIE_STEP,
        required_readings=2,
        threshold=threshold,
        inclusive=False,
    )
    daily_episodes = Counter(episode.qualified_at.date() for episode in sensor.episodes)
    stamps = sorted(records)
    cadence = Counter(int((b - a).total_seconds()) for a, b in zip(stamps, stamps[1:]))
    week = timedelta(days=7)
    week_slots = week // COLMSLIE_STEP
    weekly_summary = []
    for offset in range(0, len(sensor.stamps), week_slots):
        start = sensor.stamps[offset]
        counts = Counter(status for status, _ in sensor.slots[offset:offset + week_slots])
        per_day = [daily_episodes[(start + timedelta(days=i)).date()] for i in range(7)]
        weekly_summary.append({
            "start": start,
            "end_exclusive": start + week,
            "scheduled_slots": week_slots,
            "slot_counts": dict(counts),
            "usable_slot_fraction": counts["usable"] / week_slots,
            "candidate_episode_count": sum(per_day),
            "peak_daily_candidate_episodes": max(per_day),
        })
    aggregate = sensor.summary()
    return {
        "data_class": "public_buoy_rehearsal",
        "site_name": "Queensland buoy (site unconfirmed)",
        "timestamp_basis": "source clock as printed; timezone unconfirmed",
        "claim_ceiling": "PUBLIC_BUOY_CANDIDATE_EPISODES_ONLY",
        "schedule": {"start": REPLAY_START, "end": WORKLOAD_END, "interval_seconds": 600},
        "observed_timestamp_gap_counts_seconds": dict(sorted(cadence.items())),
        "rule": {"unit": "FNU", "comparison": ">", "threshold": threshold, "consecutive_readings": 2},
        "calibration": {"start": BASELINE_START, "end": REPLAY_START, "usable_slots": calibration_slots},
        "sensor_replay": {
            **aggregate,
            "raw_reading_rows": sum(len(rows) for rows in records.values()),
            "repeated_timestamps": sum(len(rows) > 1 for rows in records.values()),
            "peak_daily_candidate_episodes": max(daily_episodes.values(), default=0),
        },
        "weekly_summary": weekly_summary,
        "acknowledgement": None,
        "historical_review_workload": None,
    }


def write_receipt(output: Path, report: dict) -> None:
    payload = json.dumps(
        report, indent=2, default=lambda value: value.isoformat(), allow_nan=False
    )
    # Link a complete private file to the requested path without overwriting a prior receipt.
    with NamedTemporaryFile(dir=output.parent, mode="w", encoding="utf-8") as temp:
        temp.write(payload + "\n")
        temp.flush()
        os.link(temp.name, output)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    intake = modes.add_parser(
        "intake", help="validate and replay a normalized single-intake JSON bundle"
    )
    intake.add_argument("input", type=Path)
    intake.add_argument(
        "--validate-only",
        action="store_true",
        help="check cross-file semantics without saving a receipt",
    )
    intake.add_argument("--output", type=Path)
    colmslie = modes.add_parser(
        "colmslie", help="reproduce the public January–February 2024 dry run"
    )
    colmslie.add_argument("input", type=Path)
    colmslie.add_argument("--output", type=Path, required=True)
    workload = modes.add_parser(
        "colmslie-workload", help="replay continuous public-buoy candidate workload"
    )
    workload.add_argument("input", type=Path)
    workload.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    validate_only = getattr(args, "validate_only", False)
    if args.output is None and not validate_only:
        parser.error("provide --output or --validate-only")
    if args.output is not None and validate_only:
        parser.error("--output and --validate-only are mutually exclusive")
    try:
        data = args.input.read_bytes()
        if args.mode == "colmslie":
            result = colmslie_rehearsal(data)
        elif args.mode == "colmslie-workload":
            result = colmslie_workload(data)
        else:
            result = evaluate_intake(IntakeReplayInput.model_validate_json(data))
        if validate_only:
            print(
                "Input checks passed. Review missing-data and linkage counts in the replay receipt."
            )
        else:
            write_receipt(
                args.output,
                {
                    "report_schema_version": 1,
                    "input_sha256": sha256(data).hexdigest(),
                    **result,
                },
            )
    except (OSError, ValueError, OverflowError) as exc:
        print(f"Intake replay stopped. {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
