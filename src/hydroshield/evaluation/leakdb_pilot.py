"""Score a causal night-flow screen on a reserved LeakDB network."""

from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import dataclass
from importlib.metadata import version
import json
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq

from hydroshield.pipelines.prepare_satellite_context import sha256_file


ROLE_COLUMNS = {
    "Net1_CMH": ("demand_node_9", "demand_node_2"),
    "Hanoi_CMH": ("flow_link_1",),
}
COMMON_COLUMNS = ("scenario", "time_index", "timestamp", "label")
DAYS = 365
SAMPLES_PER_DAY = 48
TIME_STEPS = np.arange(DAYS * SAMPLES_PER_DAY)
TIMESTAMPS = np.datetime64("2017-01-01", "m") + TIME_STEPS * np.timedelta64(30, "m")


@dataclass(frozen=True)
class Scenario:
    identifier: int
    labels: np.ndarray
    scores: np.ndarray


def _json(path: Path) -> dict:
    return json.loads(path.read_bytes())


def _dump(path: Path, payload: dict) -> None:
    with path.open("x", encoding="utf-8") as file:
        json.dump(payload, file, sort_keys=True, indent=2, allow_nan=False)
        file.write("\n")


def project_originals(root: Path) -> None:
    """Keep the exact source inputs needed for scoring, in their original row groups."""
    scope = _json(root / "SCOPE.v1.json")
    source = _json(root / "SOURCE_RECEIPT.json")
    for role in (*scope["scenarios"], *scope["roles"]):
        original = root / f"{role}.original.parquet"
        if sha256_file(original) != source[role]["sha256"]:
            raise ValueError(f"unexpected publisher file: {original.name}")
    projections = {}
    for role, spec in scope["roles"].items():
        original = pq.ParquetFile(root / f"{role}.original.parquet")
        columns = [*COMMON_COLUMNS, *ROLE_COLUMNS[spec["network"]]]
        destination = root / f"{role}.parquet"
        schema = original.read_row_group(0, columns=columns).schema
        with pq.ParquetWriter(destination, schema, compression="zstd") as writer:
            for index in range(original.num_row_groups):
                writer.write_table(original.read_row_group(index, columns=columns))
        projections[role] = {"columns": columns, "source_row_groups": original.num_row_groups}
    members = [
        "SCOPE.v1.json", "SOURCE_RECEIPT.json", "validation.original.parquet", "test.original.parquet",
        *(f"{role}.parquet" for role in scope["roles"]),
    ]
    _dump(root / "INPUTS.v1.json", {
        "schema_version": 1, "files": {name: sha256_file(root / name) for name in members},
        "projections": projections,
    })


def _runs(labels: np.ndarray) -> np.ndarray:
    return np.flatnonzero(np.diff(np.r_[False, labels, False])).reshape(-1, 2)


def _scores(inflow: np.ndarray, prior_days: int) -> np.ndarray:
    window = inflow.reshape(DAYS, SAMPLES_PER_DAY)[:, 4:12]
    night = np.where(np.isfinite(window).all(axis=1), window.min(axis=1), np.nan)
    return relative_night_flow_scores(night, prior_days)


def relative_night_flow_scores(night_minima: np.ndarray, prior_days: int) -> np.ndarray:
    """Compare each complete night with its immediately preceding reference nights."""
    scores = np.full(len(night_minima), np.nan)
    if len(night_minima) <= prior_days:
        return scores
    windows = np.lib.stride_tricks.sliding_window_view(night_minima, prior_days + 1)
    previous = np.median(windows[:, :-1], axis=1)
    eligible = np.isfinite(windows).all(axis=1) & (previous > 0)
    np.divide(windows[:, -1] - previous, previous, where=eligible, out=scores[prior_days:])
    return scores


def _role(root: Path, role: str, spec: dict, projection: dict, prior_days: int) -> tuple[list[Scenario], list[dict]]:
    split = spec["publisher_split"]
    rows = pq.read_table(root / f"{split}.original.parquet").to_pylist()
    metadata = {row["scenario"]: row for row in rows if row["network"] == spec["network"]}
    data = pq.ParquetFile(root / f"{role}.parquet")
    if data.num_row_groups != projection["source_row_groups"] or data.schema_arrow.names != projection["columns"]:
        raise ValueError(f"unexpected parquet projection: {role}")
    expected_steps = TIME_STEPS + 1
    seen = set()
    scenarios, excluded = [], []
    for row_group in range(data.num_row_groups):
        series = data.read_row_group(row_group)
        identifier, = np.unique(series["scenario"].to_numpy())
        identifier = int(identifier)
        if identifier in seen:
            raise ValueError(f"repeated scenario in {role}: {identifier}")
        seen.add(identifier)
        meta = metadata[identifier]
        if (
            meta["assigned_split"] != split or meta["time_step_min"] != 30 or meta["duration_hours"] != 8760
            or not np.array_equal(series["time_index"].to_numpy(), expected_steps)
            or not np.array_equal(series["timestamp"].to_numpy(), TIMESTAMPS)
        ):
            raise ValueError(f"unexpected split or incomplete time grid: {role}/{identifier}")
        labels = series["label"].to_numpy()
        if (
            not np.isin(labels, [0, 1]).all() or labels.sum() != meta["n_labelled_steps"]
            or len(_runs(labels.astype(bool))) != meta["n_label_events"]
        ):
            raise ValueError(f"publisher label inventory differs: {role}/{identifier}")
        if meta["n_stale_leak_files"] or not meta["labels_explained_by_leaks"]:
            excluded.append({
                "scenario": identifier, "stale_files": meta["n_stale_leak_files"],
                "labels_explained_by_leaks": meta["labels_explained_by_leaks"], "note": meta["qc_notes"],
            })
            continue
        if spec["network"] == "Net1_CMH":
            inflow = -(series["demand_node_9"].to_numpy() + series["demand_node_2"].to_numpy())
        else:
            inflow = series["flow_link_1"].to_numpy()
        scenarios.append(Scenario(identifier, labels.astype(bool), _scores(inflow, prior_days)))
    return scenarios, excluded


def _normal_days(series: Scenario) -> np.ndarray:
    return ~series.labels.reshape(DAYS, SAMPLES_PER_DAY).any(axis=1)


def _decision_days(series: Scenario, bounds: list[int]) -> np.ndarray:
    first, last = bounds
    return np.flatnonzero(np.isfinite(series.scores[first:last])) + first


def _tally(series: Scenario, bounds: list[int], threshold: float) -> dict:
    days = _decision_days(series, bounds)
    normal = _normal_days(series)[days]
    decision_steps = days * SAMPLES_PER_DAY + 12
    reviewed = series.scores[days] > threshold
    live = series.labels[decision_steps]
    first, last = np.array(bounds) * SAMPLES_PER_DAY
    events = []
    counts = Counter()
    for onset, end in _runs(series.labels):
        if not first <= onset < last:
            counts["events_with_onset_outside_window"] += 1
            continue
        during = (decision_steps >= onset) & (decision_steps < end)
        if not during.any():
            counts["events_without_eligible_decision"] += 1
            continue
        detections = decision_steps[during & reviewed]
        events.append({
            "first_label_step": int(onset) + 1,
            "last_label_step": int(end),
            "first_positive_decision_step": int(detections[0]) + 1 if len(detections) else None,
            "delay_hours": (int(detections[0]) - int(onset)) / 2 if len(detections) else None,
        })
    counts.update({
        "eligible_decision_days": len(days),
        "ineligible_decision_days": bounds[1] - bounds[0] - len(days),
        "eligible_whole_normal_days": int(normal.sum()),
        "false_reviews_on_whole_normal_days": int((normal & reviewed).sum()),
        "off_event_reviews": int((~live & reviewed).sum()),
        "reviews": int(reviewed.sum()),
        "eligible_events": len(events),
        "detected_events": sum(event["delay_hours"] is not None for event in events),
    })
    counts.setdefault("events_with_onset_outside_window", 0)
    counts.setdefault("events_without_eligible_decision", 0)
    return {"scenario": series.identifier, "counts": dict(counts), "events": events}


def _summary(scenarios: list[Scenario], excluded: list[dict], bounds: list[int], threshold: float) -> dict:
    rows = [_tally(series, bounds, threshold) for series in scenarios]
    counts = Counter()
    for row in rows:
        counts.update(row["counts"])
    delays = [event["delay_hours"] for row in rows for event in row["events"] if event["delay_hours"] is not None]
    events, normal = counts["eligible_events"], counts["eligible_whole_normal_days"]
    return {
        "scenarios_attempted": len(scenarios) + len(excluded), "scenarios_scored": len(scenarios),
        "excluded_scenarios": excluded, "counts": dict(counts),
        "event_recall": counts["detected_events"] / events if events else None,
        "false_reviews_per_100_normal_days": 100 * counts["false_reviews_on_whole_normal_days"] / normal if normal else None,
        "median_detection_delay_hours": float(np.median(delays)) if delays else None,
        "no_review_baseline": {"detected_events": 0, "false_reviews_on_whole_normal_days": 0},
        "scenarios": rows,
    }


def evaluate(root: Path) -> dict:
    index = _json(root / "INPUTS.v1.json")
    for name, digest in index["files"].items():
        if Path(name).name != name or sha256_file(root / name) != digest:
            raise ValueError(f"snapshot input hash differs: {name}")
    scope = _json(root / "SCOPE.v1.json")
    roles = scope["roles"]
    prior_days = scope["detector"]["prior_days"]
    scenarios = {
        role: _role(root, role, spec, index["projections"][role], prior_days) for role, spec in roles.items()
    }
    calibration, cal_excluded = scenarios["calibration"]
    cal_bounds = roles["calibration"]["day_range"]
    normal_scores = np.concatenate([
        series.scores[days[_normal_days(series)[days]]] for series in calibration
        for days in [_decision_days(series, cal_bounds)]
    ])
    threshold = float(np.quantile(normal_scores, scope["detector"]["calibration_quantile"], method="higher"))
    tested = {
        role: _summary(*scenarios[role], roles[role]["day_range"], threshold)
        for role in ("in_network_reference", "held_out_network")
    }
    held = tested["held_out_network"]
    limits = scope["metrics"]["candidate_replication_thresholds"]
    qualifies = (
        held["counts"]["eligible_events"] >= limits["eligible_events"]
        and held["event_recall"] is not None and held["event_recall"] >= limits["minimum_event_recall"]
        and held["false_reviews_per_100_normal_days"] is not None
        and held["false_reviews_per_100_normal_days"] <= limits["maximum_false_reviews_per_100_normal_days"]
    )
    return {
        "schema_version": 1, "scope": scope, "inputs_sha256": sha256_file(root / "INPUTS.v1.json"),
        "dependencies": {name: version(name) for name in ("numpy", "pyarrow")},
        "calibration": {
            "scenarios_scored": len(calibration), "excluded_scenarios": cal_excluded,
            "eligible_whole_normal_days": len(normal_scores), "threshold": threshold,
        },
        "decision": "REPLICATE_OFFLINE" if qualifies else "HOLD_ADVANCEMENT",
        "test": tested,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--project-originals", action="store_true")
    args = parser.parse_args()
    if args.project_originals:
        project_originals(args.snapshot)
    if args.output is not None:
        _dump(args.output, evaluate(args.snapshot))
    elif not args.project_originals:
        parser.error("provide --output or --project-originals")


if __name__ == "__main__":
    main()
