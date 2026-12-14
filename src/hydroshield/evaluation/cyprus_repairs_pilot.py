"""Replay a frozen night-flow screen against public district repair-log dates."""

from __future__ import annotations

import argparse
from bisect import bisect_left
from datetime import timedelta
import json
from pathlib import Path

import numpy as np
import pandas as pd

from hydroshield.evaluation.leakdb_pilot import relative_night_flow_scores
from hydroshield.pipelines.prepare_satellite_context import sha256_file


FIRST_HOUR = 2
DECISION_HOUR = 6
BINS_PER_NIGHT = (DECISION_HOUR - FIRST_HOUR) * 2
MATCH_DAYS = 7
PLACEBO_REPLAYS = 999


def _read_json(path: Path) -> dict:
    return json.loads(path.read_bytes())


def _timestamps(values: pd.Series) -> pd.Series:
    parsed = pd.to_datetime(values, format="mixed", errors="raise")
    if parsed.isna().any() or not pd.api.types.is_datetime64_dtype(parsed):
        raise ValueError("expected complete source-clock timestamps without a timezone")
    return parsed


def _daily_scores(path: Path, days: pd.DatetimeIndex, detector: dict) -> tuple[pd.Series, dict]:
    data = pd.read_csv(path)
    stamp = _timestamps(data["result_time"])
    if stamp.duplicated().any():
        raise ValueError(f"duplicate exact inlet-flow timestamp: {path.name}")
    flow = pd.to_numeric(data["Flow"], errors="raise")
    replaced = data.get("replaced", pd.Series(False, index=data.index))
    if not pd.api.types.is_bool_dtype(replaced) or replaced.isna().any():
        raise ValueError(f"invalid replacement flags: {path.name}")
    measured = np.isfinite(flow) & (flow > 0) & ~replaced
    night = stamp.dt.hour.between(FIRST_HOUR, DECISION_HOUR - 1)
    bins = flow[night & measured].groupby(stamp[night & measured].dt.floor("30min")).agg(
        observations="size", median="median",
    )
    interval_starts = pd.DatetimeIndex(
        (days.to_numpy()[:, None] + pd.to_timedelta(np.arange(FIRST_HOUR * 2, DECISION_HOUR * 2) * 30, unit="min").to_numpy()).ravel()
    )
    values = bins["median"].where(bins["observations"] >= detector["minimum_observations_per_half_hour"])
    grid = values.reindex(interval_starts).to_numpy().reshape(-1, BINS_PER_NIGHT)
    minima = grid.min(axis=1)
    scores = relative_night_flow_scores(minima, detector["prior_consecutive_nights"])
    inventory = {
        "source_flow_rows": len(data),
        "publisher_replacements_excluded": int(replaced.sum()),
        "nonpositive_or_missing_flow_rows": int((~(np.isfinite(flow) & (flow > 0))).sum()),
        "nights_with_all_required_bins_before_baseline_gate": int(np.count_nonzero(np.isfinite(minima))),
    }
    return pd.Series(scores, index=days), inventory


def _match_reviews(report_days: list[int], reviews: list[int]) -> dict[int, int]:
    # Both lists are ascending. Giving each deadline its earliest suitable review
    # leaves later reviews available for the subsequent windows.
    matches: dict[int, int] = {}
    first_available = 0
    for day in report_days:
        index = bisect_left(reviews, day - MATCH_DAYS, lo=first_available)
        if index < len(reviews) and reviews[index] < day:
            matches[day] = reviews[index]
            first_available = index + 1
    return matches


def _area_metrics(
    scores: pd.Series, notices: pd.DataFrame, scope: dict, random: np.random.Generator,
) -> tuple[dict, np.ndarray]:
    role = scope["roles"]
    rules = scope["reference_rules"]
    review_span = scores.loc[role["review_days_start"]:role["review_days_end_inclusive"]]
    eligible = review_span.index[review_span.notna()]
    threshold = scope["calibration"]["threshold"]
    origin = review_span.index[0]
    score_dates = review_span.index
    alerts = review_span.index[review_span > threshold]
    target = notices["topic"].isin(rules["target_topics"]) & notices["action"].str.strip().str.upper().isin(
        rules["qualifying_actions"]
    )
    notice_dates = pd.DatetimeIndex(notices.loc[target, "day"].unique()).sort_values()
    # Keep out-of-coverage report-days visible. Only assess dates within the chosen period.
    notice_dates = notice_dates[(notice_dates >= origin) & (notice_dates <= score_dates[-1])]
    eligible_days = set((eligible - origin).days)
    report_days = (notice_dates - origin).days.to_list()
    admitted = [
        day for day in report_days
        if sum(day - offset in eligible_days for offset in range(1, MATCH_DAYS + 1))
        >= rules["min_eligible_days_per_window"]
    ]
    actual_matches = _match_reviews(admitted, (alerts - origin).days.to_list())

    log_days = pd.DatetimeIndex(notices["day"].unique()).sort_values()
    blocked = {
        day + timedelta(days=offset) for day in log_days for offset in range(-MATCH_DAYS, 2)
    }
    off_window = pd.DatetimeIndex([
        day for day in eligible if log_days[0] <= day <= log_days[-1] and day not in blocked
    ])
    off_window_alerts = alerts.intersection(off_window)
    monthly = pd.Series((eligible - origin).days, index=eligible)
    alert_counts = pd.Series(1, index=alerts).groupby(alerts.to_period("M")).size()
    strata = [
        (days.to_numpy(), int(alert_counts.get(month, 0)))
        for month, days in monthly.groupby(eligible.to_period("M"))
    ]
    placebo = np.zeros(PLACEBO_REPLAYS, dtype=int)
    for replay in range(PLACEBO_REPLAYS):
        reviews = sorted(
            int(day) for days, count in strata if count
            for day in random.choice(days, size=count, replace=False)
        )
        placebo[replay] = len(_match_reviews(admitted, reviews))

    def date(offset: int) -> str:
        return (origin + timedelta(days=offset)).date().isoformat()

    return {
        "marked_log_span": [log_days[0].date().isoformat(), log_days[-1].date().isoformat()],
        "all_publisher_log_rows": len(notices),
        "attempted_area_days": len(review_span),
        "eligible_area_days": len(eligible),
        "unavailable_area_days": len(review_span) - len(eligible),
        "review_days": len(alerts),
        "off_window_eligible_days": len(off_window),
        "off_window_review_days": len(off_window_alerts),
        "candidate_report_days": len(report_days),
        "eligible_report_days": len(admitted),
        "matched_report_days": len(actual_matches),
        "eligible_log_matches": [
            {"log_date": date(day), "first_assigned_review_date": date(actual_matches[day]) if day in actual_matches else None}
            for day in admitted
        ],
    }, placebo


def evaluate(root: Path, calibration_scorecard: Path) -> dict:
    scope_path = root / "SCOPE.v1.json"
    scope = _read_json(scope_path)
    receipt = root / "SOURCE_RECEIPT.json"
    if sha256_file(receipt) != scope["input_inventory_sha256"]:
        raise ValueError("source inventory differs from the frozen scope")
    inventory = _read_json(receipt)
    areas = scope["roles"]["external_areas"]
    expected = {*(f"{area}.csv" for area in areas), "leak_reports.csv", "README.md", "LICENSE.md"}
    if set(inventory["files"]) != expected:
        raise ValueError("missing or unexpected source files")
    for name, asset in inventory["files"].items():
        if sha256_file(root / name) != asset["sha256"]:
            raise ValueError(f"source bytes differ from the frozen receipt: {name}")
    calibration = scope["calibration"]
    if (
        sha256_file(calibration_scorecard) != calibration["scorecard_sha256"]
        or _read_json(calibration_scorecard)["calibration"]["threshold"] != calibration["threshold"]
    ):
        raise ValueError("calibration scorecard or threshold differs from the frozen simulation")
    roles = scope["roles"]
    detector = scope["detector"]
    calendar = pd.date_range(
        pd.Timestamp(roles["review_days_start"]) - timedelta(days=detector["prior_consecutive_nights"]),
        roles["review_days_end_inclusive"], freq="D",
    )
    repairs = pd.read_csv(root / "leak_reports.csv", keep_default_na=False)
    repairs["day"] = _timestamps(repairs["timestamp"]).dt.normalize()
    if set(repairs["area"]) != set(areas):
        raise ValueError("repair log area coverage differs from the pinned cohort")
    random = np.random.default_rng(scope["reference_rules"]["placebo_seed"])
    districts = {}
    placebo = np.zeros(PLACEBO_REPLAYS, dtype=int)
    for area in areas:
        scores, quality = _daily_scores(root / f"{area}.csv", calendar, detector)
        result, null = _area_metrics(scores, repairs.loc[repairs["area"] == area], scope, random)
        districts[area] = {**result, **quality}
        placebo += null

    count_names = (
        "attempted_area_days", "eligible_area_days", "unavailable_area_days", "review_days",
        "off_window_eligible_days", "off_window_review_days", "candidate_report_days",
        "eligible_report_days", "matched_report_days",
    )
    totals = {key: sum(area[key] for area in districts.values()) for key in count_names}
    links, candidates = totals["matched_report_days"], totals["eligible_report_days"]
    matched_fraction = links / candidates if candidates else None
    off_days = totals["off_window_eligible_days"]
    off_window_rate = 100 * totals["off_window_review_days"] / off_days if off_days else None
    placebo_limit = int(np.quantile(placebo, 0.95, method="higher"))
    represented = sum(area["eligible_report_days"] > 0 for area in districts.values())
    gates = scope["proposed_expansion_criteria"]
    passes = (
        candidates >= gates["minimum_eligible_area_report_days"]
        and represented >= gates["minimum_areas_with_eligible_reports"]
        and matched_fraction is not None and matched_fraction >= gates["minimum_pre_report_match_rate"]
        and off_window_rate is not None and off_window_rate <= gates["maximum_unmatched_reviews_per_100_off_window_days"]
        and links > placebo_limit
    )
    return {
        "schema_version": 1, "scope_sha256": sha256_file(scope_path),
        "source_receipt_sha256": sha256_file(receipt), "frozen_calibration": calibration,
        "totals": totals, "areas_with_eligible_reports": represented,
        "pre_report_match_rate": matched_fraction, "off_window_reviews_per_100_days": off_window_rate,
        "placebo": {"replays": len(placebo), "median_matches": float(np.median(placebo)),
                    "95th_percentile_matches": placebo_limit},
        "decision": "ADVANCE_TO_INDEPENDENT_REVIEW" if passes else "HOLD_ADVANCEMENT",
        "districts": districts,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--calibration", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    payload = evaluate(args.snapshot, args.calibration)
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(payload, stream, indent=2, sort_keys=True, allow_nan=False)
        stream.write("\n")


if __name__ == "__main__":
    main()
