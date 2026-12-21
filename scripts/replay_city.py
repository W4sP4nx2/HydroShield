"""Reproduce the aggregate municipal comparisons in the local dashboard."""

import asyncio
import csv
from datetime import UTC, datetime
from decimal import Decimal, ROUND_HALF_UP
from hashlib import sha256
import json
import math
from pathlib import Path
from statistics import median
import subprocess
from tempfile import TemporaryDirectory

from backend.cluster.city_monitor import SHIFTS
from backend.cluster.river_engine import Engine
from scripts.municipal_sources import ROOT, ARCHIVE, SITE

SERIES = "4d4ea8ce10c54417bd60ece0e3bd6f4d"
METHODS = ("rust", "linear", "previous")
OUTPUT = ROOT / "frontend/demo/municipal-results.js"


def levels(folder, year, pins):
    start = datetime(year, 1, 1, tzinfo=UTC)
    n = (datetime(year + 1, 1, 1, tzinfo=UTC) - start).days * 288
    result = {}
    for month in range(1, 13):
        path = folder / f"{year}-{month:02d}.csv"
        raw = path.read_bytes()
        if len(raw) > 2_000_000 or path.is_symlink():
            raise ValueError("Unbounded or redirected archive")
        pins[path.name] = sha256(raw).hexdigest()
        last = -1
        rows = csv.DictReader(raw.decode("utf-8-sig").splitlines())
        for r in rows:
            if (
                r["monitoring_location_id"],
                r["time_series_id"],
                r["parameter_code"],
                r["statistic_id"],
                r["unit_of_measure"],
            ) != (SITE, SERIES, "00065", "00011", "ft"):
                raise ValueError("Unexpected gauge series or unit")
            stamp = datetime.fromisoformat(r["time"])
            if (
                stamp.tzinfo != UTC
                or stamp.second
                or stamp.microsecond
                or stamp.minute % 5
            ):
                raise ValueError("Off-grid clock")
            slot = int((stamp - start).total_seconds()) // 300
            if slot <= last:
                raise ValueError("Unordered readings")
            last = slot
            if (stamp.year, stamp.month) != (year, month):
                if (
                    stamp.year == year + int(month == 12)
                    and stamp.day == 1
                    and stamp.hour == stamp.minute == 0
                    and stamp.month == month % 12 + 1
                ):
                    continue  # each response also includes the start of the next month
                raise ValueError("Out of bounds")
            if r["approval_status"] != "Approved" or r["qualifier"] not in (
                "",
                "['REVISED']",
            ):
                continue
            mm = int(
                (Decimal(r["value"]) * Decimal("304.8")).to_integral_value(
                    rounding=ROUND_HALF_UP
                )
            )
            if not -100000 <= mm <= 100000:
                raise ValueError("Bad level")
            result[slot] = mm
    if len(result) < 0.95 * n:
        raise ValueError("Insufficient coverage")
    return result, n


def windows(series, slots):
    for t in range(6, slots - 3):
        if all(i in series for i in range(t - 6, t + 4)):
            yield (
                t,
                [series[i] for i in range(t - 6, t + 1)],
                [series[i] for i in range(t + 1, t + 4)],
            )


def forecasts(rows):
    # Only the seven inputs go into the native process. The three outcomes stay here.
    batch = "".join(" ".join(map(str, history)) + "\n" for _, history, _ in rows)
    with TemporaryDirectory() as tmp:
        exe = Path(tmp) / "municipal-replay"
        subprocess.run(
            [
                "rustc",
                "--edition=2024",
                "-O",
                str(ROOT / "scripts/replay_city.rs"),
                "-o",
                str(exe),
            ],
            cwd=ROOT / "src/river-rs",
            check=True,
        )
        raw = subprocess.run(
            [exe], input=batch, text=True, check=True, capture_output=True
        ).stdout
    return [tuple(map(int, row.split())) for row in raw.splitlines()]


def ratio(n, d):
    return round(n / d, 5) if d else None


def score(series, rows, predictions, band):
    crossings = {
        i
        for i, v in series.items()
        if v >= band and i - 1 in series and series[i - 1] < band
    }
    reachable = set()
    leads = {name: {} for name in METHODS}
    counts = {name: [0, 0] for name in METHODS}
    eligible = positive = 0
    for (t, h, future), pred in zip(rows, predictions, strict=True):
        last = h[-1]
        if last >= band:
            continue
        eligible += 1
        first = next((i for i, height in enumerate(future, 1) if height >= band), None)
        if first:
            reachable.add(t + first)
            positive += 1
        linear = [last + k * (last - h[-2]) for k in range(1, 4)]
        for name, path in zip(METHODS, (pred, linear, (last,) * 3), strict=True):
            if len(path) != 3:
                raise ValueError("Bad projection")
            if max(path) >= band:
                if first:
                    counts[name][0] += 1
                    leads[name].setdefault(t + first, first * 5)
                else:
                    counts[name][1] += 1
    if not reachable <= crossings:
        raise ValueError("Inconsistent labels")
    methods = {}
    for name in METHODS:
        tp, fp = counts[name]
        hits = len(leads[name])
        methods[name] = dict(
            warned=hits,
            missed=len(reachable) - hits,
            recall=ratio(hits, len(reachable)),
            lead_min=median(leads[name].values()) if hits else None,
            true_windows=tp,
            false_windows=fp,
            precision=ratio(tp, tp + fp),
            false_per_day=ratio(fp * 288, eligible),
            window_recall=ratio(tp, positive),
            accuracy=ratio(eligible - positive - fp + tp, eligible),
        )
    return dict(
        band_mm=band,
        observed=len(crossings),
        reachable=len(reachable),
        eligible=eligible,
        positive=positive,
        methods=methods,
    )


async def energy():
    # IPART NSW 2010/11, Table A.13. Withhold Hunter 2010/11 (text 498, table 499).
    series = {"Sydney": [283, 273, 276, 284, 272], "Hunter": [570, 473, 487, 503, None]}
    annual = {
        name: [v / 1000 if v is not None else None for v in values]
        for name, values in series.items()
    }
    # Seoul Metropolitan City study, Table 5, 2020 raw pumping.
    raw = 133654324 / 1079674327
    if round(raw, 4) != 0.1238:
        raise ValueError("Published intensity mismatch")
    async with Engine() as engine:
        demo = {
            name: (await engine.energy(SHIFTS[name])).ratio
            for name in ("reference", "peak")
        }
    return dict(
        seoul=round(raw, 4),
        annual=annual,
        demo=demo,
        sydney_change_pct=round(
            100 * (annual["Sydney"][-1] / annual["Sydney"][0] - 1), 2
        ),
    )


def evaluate():
    pins = {}
    training, _ = levels(ARCHIVE, 2024, pins)
    threshold = sorted(training.values())[math.ceil(0.99 * len(training)) - 1]
    data, n = levels(ARCHIVE, 2025, pins)
    rows = list(windows(data, n))
    native = forecasts(rows)
    return {
        "gauge": SITE,
        "year": 2025,
        "valid": len(data),
        "slots": n,
        "complete": len(rows),
        "possible": n - 9,
        "demo": score(data, rows, native, 2400),
        "sensitivity": score(data, rows, native, threshold),
        "energy": asyncio.run(energy()),
        "source_digest": sha256(json.dumps(pins, sort_keys=True).encode()).hexdigest(),
        "algorithm": sha256(
            (ROOT / "src/river-rs/src/forecast.rs").read_bytes()
        ).hexdigest(),
    }


def render(record):
    return (
        "'use strict';\n// Local historical replay. Reproduce with scripts/replay_city.py\n"
        + (
            "window.HydroShieldMunicipal = "
            + json.dumps(record, sort_keys=True, indent=2, allow_nan=False)
            + ";\n"
        )
    )


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report = evaluate()
    if args.output:
        with args.output.open("x") as f:
            f.write(render(report))
    elif render(report) != OUTPUT.read_text():
        raise SystemExit("Aggregate mismatch, keep previous receipt for review")
    print(json.dumps(report, sort_keys=True))
