"""Fit station weights offline, then benchmark the compiled local worker on a later calendar year."""
import argparse
import asyncio
from hashlib import sha256
import json
from pathlib import Path
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.cluster.river_engine import Engine  # noqa: E402
from scripts.river_history import ARCHIVE, YEARS, download, sample  # noqa: E402

WEIGHTS = ROOT / "src/river-rs/src/weights.rs"
REPORT = ROOT / "backend/cluster/river_benchmark.json"
HOLDOUT = 2025
SPLIT = 3


def fit(x, y):
    """Robust direct regression, one model per lead. Residuals and stabilizer in mm."""
    coef = np.zeros((x.shape[1], 3))
    for j in range(3):
        for _ in range(35):
            w = 1 / np.maximum(0.75, np.abs(y[:, j] - x @ coef[:, j]))
            lhs = x.T @ (x * w[:, None]) + np.eye(x.shape[1]) * 2
            coef[:, j] = np.linalg.solve(lhs, x.T @ (y[:, j] * w))
    if not np.isfinite(coef).all():
        raise ValueError("Unstable river calibration")
    return coef


def train(rows):
    stage, rain, target = (np.asarray(col) for col in zip(*rows))
    change = np.diff(stage, axis=1)[:, -3:][:, ::-1]
    x = np.column_stack((change, rain[:, -1]/100, rain[:, -3:-1].sum(1)/100, rain[:, :3].sum(1)/100))
    moving = np.max(np.abs(change), axis=1) > SPLIT
    lines = ["// Generated from 2022–24 Savages Crossing history by scripts/benchmark_river.py.",
             f"pub const SPLIT: i32 = {SPLIT};"]
    for name, mask in (("QUIET", ~moving), ("MOVING", moving)):
        if mask.sum() < 100 or (x[mask, 3:].sum(1) > 0).sum() < 30:
            raise ValueError("Insufficient stage or rainfall history")
        for kind, n in (("LEVEL", 3), ("RAIN", 6)):
            b = fit(x[mask, :n], target[mask])
            lines.append(f"pub const {name}_{kind}: [[f64; 3]; {n}] = [")
            lines += ["    [" + ", ".join(f"{v:.8f}" for v in row) + "]," for row in b]
            lines.append("];")
    return "\n".join(lines) + "\n"


def training(folder=ARCHIVE):
    rows, counts = [], {}
    for year in YEARS:
        if year >= HOLDOUT:
            continue
        observations, possible = sample(year, folder)
        rows.extend(observations)
        counts[year] = {"used": len(observations), "possible": possible}
    return train(rows), counts


def frame(stage, rain):
    values = " ".join(f"{(i-6)*3600}:{v-stage[-1]}" for i, v in enumerate(stage))
    if rain:
        values += " RAIN " + " ".join(f"{(i-5)*3600}:{r}" for i, r in enumerate(rain))
    return "LOAD 0 " + values


def summary(errors):
    """Column order is forecast, previous reading, level-only regression, original trend."""
    values = np.asarray(errors, dtype=np.int64)
    return {"n": len(values), **{
        name: np.round(np.abs(values[:, i]).mean(axis=0), 4).tolist()
        for i, name in enumerate(("forecast", "previous", "level_only", "old_trend"))}}


async def evaluate(rows):
    errors, wet = [], []
    async with Engine() as engine:
        for stage, rain, target in rows:
            model = await engine.read(frame(stage, rain))
            level = await engine.read(frame(stage, []))
            if model.method != "rain" or level.method != "level":
                raise ValueError("Forecast did not use the intended inputs")
            # The former model uses all 21 pairwise slopes on a regular seven-hour trace.
            slope = np.median([(stage[j]-stage[i])/(j-i) for j in range(7) for i in range(j)])
            old = np.copysign(np.floor(abs(slope)*np.array([1, 1.8, 2.44]) + .5), slope)
            row = np.asarray([model.forecast, (0, 0, 0), level.forecast, old], dtype=np.int64) - target
            errors.append(row)
            if sum(rain):
                wet.append(row)
    if not wet:
        raise ValueError("No wet windows")
    return {"all": summary(errors), "wet": summary(wet)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("download", "fit", "benchmark", "verify"))
    args = parser.parse_args()
    if args.action == "download":
        download()
        return
    weights, train_counts = training()
    if args.action == "fit":
        candidate = ROOT / "tmp" / WEIGHTS.name
        candidate.parent.mkdir(exist_ok=True)
        candidate.write_text(weights)
        print(f"Review {candidate} against the pinned source before rebuilding.")
        return
    if WEIGHTS.read_text() != weights:
        raise ValueError("Calibration mismatch. Inspect the source snapshot before refitting.")
    rows, possible = sample(HOLDOUT)
    scores = asyncio.run(evaluate(rows))
    report = dict(year=HOLDOUT, possible=possible, training=train_counts, **scores,
                  sources={p.name: sha256(p.read_bytes()).hexdigest()
                           for year in YEARS for var in ("100.00", "10.00")
                           for p in [ARCHIVE / f"{year}-{var}.json"]},
                  weights=sha256(WEIGHTS.read_bytes()).hexdigest())
    print(json.dumps(scores, indent=2))
    encoded = json.dumps(report, indent=2, sort_keys=True) + "\n"
    if args.action == "verify":
        if REPORT.read_text() != encoded:
            raise ValueError("Benchmark changed")
    else:
        candidate = ROOT / "tmp" / REPORT.name
        candidate.parent.mkdir(exist_ok=True)
        candidate.write_text(encoded)
        print(f"Review {candidate} before updating the benchmark fixture.")


if __name__ == "__main__":
    main()
