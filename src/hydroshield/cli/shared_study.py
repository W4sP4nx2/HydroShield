"""Replay the joint daily review rule from pinned historical observations."""

import argparse
import csv
from hashlib import sha256
import json
from pathlib import Path

from hydroshield.cli.rise_study import FROZEN_SHA256
from hydroshield.cli.station_packet import TRACE
from hydroshield.evaluation.shared_sources import inputs, score_grid, PLAN, INVENTORY
from hydroshield.evaluation.shared_reviews import run_cohort
from hydroshield.evaluation.hackberry_signals import align

ROOT = Path(__file__).resolve().parents[3]


def coverage(series, queue, first):
    results = {}
    for lag in (1, 4):
        rows = [align(q.at, {k: series[k] for k in ("level", "flow")}, lag, first) for q in queue]
        flow = [
            r["flow_cfs"]
            for r in rows
            if r["flow_delta_1h_cfs"] is not None and r["flow_delta_6h_cfs"] is not None
        ]
        results[str(lag)] = dict(
            eligible=len(queue),
            level_history=0,
            complete_flow=len(flow),
            combined=0,
            flow_above_5470=sum(v > 5470 for v in flow),
            max_flow_cfs=max(flow, default=None),
        )
    if series["level"]:
        raise ValueError("Reassess the upstream comparison with approved levels")
    return {
        "status": "UNAVAILABLE_NO_APPROVED_LEVEL",
        "lags_h": results,
        "approved": {name: len(points) for name, points in series.items()},
    }


def run(data_root, dest):
    if dest.exists():
        raise FileExistsError(dest)
    tables = {k: [] for k in ("grid", "reviews", "metrics", "paired", "quotas")}
    cohorts = {}
    for name, station, start, n, points, ref, series in inputs(ROOT, data_root):
        queue, grid, limits, parity = score_grid(data_root, name, points, start, n, ref)
        tables["grid"].extend(grid)
        report = run_cohort(name, start, points, queue, grid, limits, tables)
        cohorts[name] = dict(name=station, **report, parity=parity)
        if series:
            cohorts[name]["upstream"] = coverage(series, queue, start)
    summary = dict(
        schema_version=1,
        status="RESEARCH_ONLY",
        deployment_authorized=False,
        refitted=False,
        plan_sha256=PLAN,
        sources_2026_sha256=INVENTORY,
        trace_2025_sha256=TRACE,
        frozen_sha256=FROZEN_SHA256,
        cohorts=cohorts,
        sha256={},
    )
    dest.mkdir(parents=True, exist_ok=False)
    for name, rows in tables.items():
        path = dest / (name + ".csv")
        with path.open("x", newline="") as out:
            writer = csv.DictWriter(out, fieldnames=list(rows[0]), lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
        summary["sha256"][path.name] = sha256(path.read_bytes()).hexdigest()
    with (dest / "summary.json").open("x") as out:
        json.dump(summary, out, indent=2, sort_keys=True, allow_nan=False)
        out.write("\n")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", required=True, type=Path)
    parser.add_argument("--destination", required=True, type=Path)
    args = parser.parse_args()
    print(run(args.data_root, args.destination)["sha256"])
