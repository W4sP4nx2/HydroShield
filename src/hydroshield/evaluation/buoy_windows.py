"""Construct causal, printed-clock turbidity windows from the pinned Queensland buoy."""

from __future__ import annotations

from collections import Counter, defaultdict
import csv
from datetime import datetime, timedelta
from hashlib import sha256
import io
from math import isfinite, log1p
from pathlib import Path
from statistics import quantiles

from hydroshield.cli.replay_intake import COLMSLIE_SHA256, COLMSLIE_STEP
from hydroshield.evaluation.turbidity_replay import Slot, collapse_slot


SOURCE = Path("data/raw/formatter-sources-2026-12-04/colmslie-official.csv")
SPLITS = {
    "base": (datetime(2023, 12, 1), datetime(2024, 7, 1)),
    "adapt": (datetime(2024, 7, 1), datetime(2024, 11, 1)),
    "forward": (datetime(2024, 11, 1), datetime(2025, 3, 13)),
}
HORIZONS = (30, 120)
HISTORY_SLOTS = 13


def _read_records(data_root: Path) -> dict[datetime, list[Slot]]:
    root = data_root.resolve(strict=True)
    source = (root / SOURCE).resolve(strict=True)
    if not source.is_relative_to(root):
        raise ValueError("Colmslie input must remain in the data workspace")
    raw = source.read_bytes()
    if sha256(raw).hexdigest() != COLMSLIE_SHA256:
        raise ValueError("Colmslie input differs from the pinned Queensland snapshot")
    reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig"), newline=""))
    units = next(reader, {})
    if units.get("Timestamp") != "Units" or units.get("Turbidity") != "FNU":
        raise ValueError("Expected the Colmslie turbidity units row in FNU")
    records = defaultdict(list)
    for row in reader:
        stamp = datetime.fromisoformat(row["Timestamp"])
        if stamp.tzinfo is not None:
            raise ValueError("Expected the printed Colmslie clock without an offset")
        value = float(row["Turbidity"]) if row["Turbidity"].strip() else None
        usable = (
            row["Turbidity [quality]"].strip() == "1020"
            and value is not None and isfinite(value) and value >= 0
        )
        records[stamp].append(("usable" if usable else "unknown", value))
    return records


def _partition(records: dict[datetime, list[Slot]], start: datetime, stop: datetime) -> tuple[dict, dict]:
    readings = {}
    counts = Counter()
    for stamp, entries in records.items():
        if not start <= stamp < stop:
            continue
        counts["raw_rows"] += len(entries)
        if (stamp - start) % COLMSLIE_STEP:
            counts["off_grid_rows"] += len(entries)
            continue
        if len(entries) > 1:
            counts["duplicate_timestamps"] += 1
            counts["duplicate_rows_discarded"] += len(entries)
            continue
        status, value = collapse_slot(entries)
        if value is None:
            counts[status] += 1
            continue
        readings[stamp] = value
    scheduled = (stop - start) // COLMSLIE_STEP
    return readings, {
        "start": start.isoformat(), "end_exclusive": stop.isoformat(),
        "scheduled_slots": scheduled,
        "raw_rows": counts["raw_rows"], "off_grid_rows": counts["off_grid_rows"],
        "duplicate_timestamps": counts["duplicate_timestamps"],
        "duplicate_rows_discarded": counts["duplicate_rows_discarded"],
        "blank_turbidity": counts["blank_turbidity"], "quality_held": counts["quality_held"],
        "absent_slots": scheduled - len(readings) - counts["duplicate_timestamps"]
        - counts["blank_turbidity"] - counts["quality_held"],
        "usable_slots": len(readings),
    }


def buoy_windows(data_root: Path) -> tuple[dict, dict]:
    """Require continuous past inputs and one observed future endpoint per horizon."""
    records = _read_records(data_root)
    raw_rows = sum(map(len, records.values()))
    splits = {}
    windows = {horizon: {} for horizon in HORIZONS}
    partitions = {role: _partition(records, start, end) for role, (start, end) in SPLITS.items()}
    calibration = partitions["base"][0]
    if len(calibration) < 2:
        raise ValueError("At least two usable base readings are required for the cutoff")
    cutoff = quantiles(calibration.values(), n=100, method="inclusive")[94]
    for role, (readings, summary) in partitions.items():
        stop = SPLITS[role][1]
        full = [
            stamp for stamp in sorted(readings)
            if all(stamp - lag * COLMSLIE_STEP in readings for lag in range(1, HISTORY_SLOTS))
        ]
        summary["full_history"] = len(full)
        summary["horizons"] = {}
        for horizon in HORIZONS:
            lead = timedelta(minutes=horizon)
            examples = []
            missing = outside = 0
            for stamp in full:
                if stamp + lead >= stop:
                    outside += 1
                    continue
                future = readings.get(stamp + lead)
                if future is None:
                    missing += 1
                    continue
                current = log1p(readings[stamp])
                examples.append({
                    "id": stamp.isoformat(), "date": stamp.date().isoformat(),
                    "values": [
                        current,
                        current - log1p(readings[stamp - 3 * COLMSLIE_STEP]),
                        current - log1p(readings[stamp - 12 * COLMSLIE_STEP]),
                    ],
                    "target": future > cutoff,
                    "current_fnu": readings[stamp], "future_fnu": future,
                })
            windows[horizon][role] = examples
            summary["horizons"][str(horizon)] = {
                "samples": len(examples),
                "positives": sum(row["target"] for row in examples),
                "unique_days": len({row["date"] for row in examples}),
                "missing_endpoints": missing,
                "outside_split_endpoints": outside,
            }
        splits[role] = summary
    return windows, {
        "source_sha256": COLMSLIE_SHA256, "raw_rows": raw_rows,
        "distinct_timestamps": len(records),
        "duplicate_timestamps": sum(len(entries) > 1 for entries in records.values()),
        "rows_outside_splits": raw_rows - sum(summary["raw_rows"] for summary in splits.values()),
        "timestamp_basis": "Printed buoy clock with unconfirmed time zone and site identity",
        "quality_code": "1020", "history_slots": HISTORY_SLOTS,
        "slot_minutes": COLMSLIE_STEP // timedelta(minutes=1),
        "cutoff_fnu": cutoff, "cutoff_basis": "Inclusive 95th percentile of usable base slots",
        "splits": splits,
    }
