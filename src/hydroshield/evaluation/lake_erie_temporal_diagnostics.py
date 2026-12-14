"""Inspect temporal sensitivity and sample coverage without refitting the frozen models."""

from __future__ import annotations

import argparse
from collections import Counter
from hashlib import sha256
from itertools import product
import json
from math import isclose, isfinite
from pathlib import Path

from sklearn.metrics import average_precision_score

from hydroshield.evaluation.lake_erie_chlorophyll_pilot import (
    FORWARD_YEARS,
    TEST_STATIONS,
    _supports_both_classes,
)


MODELS = ("field_only", "field_and_imagery")


def _read_bound_json(path: Path) -> tuple[dict, str]:
    payload = path.read_bytes()
    return json.loads(payload), sha256(payload).hexdigest()


def _ranking(rows: list[dict]) -> dict:
    labels = [row["target"] for row in rows]
    higher = sum(labels)
    ap = {
        model: float(average_precision_score(labels, [row[f"{model}_probability"] for row in rows]))
        for model in MODELS
    } if 0 < higher < len(rows) else None
    return {
        "records": len(rows),
        "visit_dates": len({row["visit_group_id"] for row in rows}),
        "higher": higher,
        "at_or_below": len(rows) - higher,
        "average_precision": ap,
        "gain": ap["field_and_imagery"] - ap["field_only"] if ap is not None else None,
    }


def _paired_rankings(predictions: list[dict], days: list[str]) -> dict:
    results = []
    for day in days:
        rows = [row for row in predictions if row["visit_group_id"] == day]
        for high, low in product(
            (r for r in rows if r["target"]), (r for r in rows if not r["target"])
        ):
            pair = {"visit_date": day, "higher_site": high["site_id"], "lower_site": low["site_id"]}
            for model in MODELS:
                p, q = high[f"{model}_probability"], low[f"{model}_probability"]
                pair[model] = "correct" if p > q else "tie" if p == q else "reversed"
            results.append(pair)
    return {
        "pairs": results,
        "counts": {model: dict(Counter(pair[model] for pair in results)) for model in MODELS},
    }


def _coverage(rows: list[dict], scored: set[str], cutoff: float) -> dict:
    summary = Counter()
    for row in rows:
        assay = row["laboratory_outcomes"].get("extracted_chla")
        exact = assay is not None and assay["qualifier"] == "=" and assay["value"] is not None
        stage = "scored" if row["record_id"] in scored else "unscored"
        summary["records"] += 1
        summary["scene_in_catalogue_window"] += row["catalogue_match_count"] > 0
        summary["passes_water_pixel_screen"] += bool(row["quality_screened_scenes"])
        summary["lab_issue_time_recorded"] += row["lab_reported_at_utc"] is not None
        summary[f"{stage}_records"] += 1
        summary[f"{stage}_exact_lab_results"] += exact
        summary[f"{stage}_above_cutoff"] += bool(exact and assay["value"] > cutoff)
    return dict(summary)


def analyze(manifest_path: Path, pixel_path: Path, score_path: Path, earlier_path: Path) -> dict:
    manifest, manifest_digest = _read_bound_json(manifest_path)
    score, score_digest = _read_bound_json(score_path)
    earlier, earlier_digest = _read_bound_json(earlier_path)
    pixels, pixel_digest = _read_bound_json(pixel_path)
    if (
        manifest["manifest_version"] != 4
        or score["manifest_sha256"] != manifest_digest
        or pixels["manifest_sha256"] != manifest_digest
        or score["pixel_receipt_sha256"] != pixel_digest
    ):
        raise ValueError("the forward scorecard must bind the v4 manifest and its pixel receipt")
    cutoff = score["target_cutoff_ug_per_l"]
    if not cutoff == earlier["target_cutoff_ug_per_l"] == manifest["classification_label_support"]["threshold_ug_per_l"]:
        raise ValueError("the two scorecards used different assay cutoffs")
    records = [
        row for row in manifest["records"]
        if row["proposed_split"] == "proposed_test"
        and row["site_id"] in TEST_STATIONS
        and row["visit_group_id"][:4] in FORWARD_YEARS
    ]
    by_id = {row["record_id"]: row for row in records}
    predictions = score["predictions"]
    scored = {row["record_id"] for row in predictions}
    if len(by_id) != len(records) or len(scored) != len(predictions):
        raise ValueError("evaluation IDs must be unique")
    scene_field_differences = []
    for pred in predictions:
        row = by_id[pred["record_id"]]
        assay = row["laboratory_outcomes"]["extracted_chla"]
        if (
            row["site_id"] != pred["site_id"]
            or row["visit_group_id"] != pred["visit_group_id"]
            or not row["quality_screened_scenes"]
            or row["quality_screened_scenes"][0]["scene_id"] != pred["scene_id"]
            or pixels["records"][pred["record_id"]]["scene_id"] != pred["scene_id"]
            or assay["qualifier"] != "="
            or not isinstance(pred["target"], bool)
            or pred["target"] != (assay["value"] > cutoff)
            or any(not isfinite(pred[f"{model}_probability"]) or not 0 <= pred[f"{model}_probability"] <= 1
                   for model in MODELS)
        ):
            raise ValueError(f"prediction and source record differ for {pred['record_id']}")
        if row["retained_imagery_scene_id"] != pred["scene_id"]:
            scene_field_differences.append({
                "record_id": pred["record_id"], "visit_date": pred["visit_group_id"],
                "manifest_retained_scene_id": row["retained_imagery_scene_id"],
                "score_selected_scene_id": pred["scene_id"],
            })

    pooled = _ranking(predictions)
    if any(not isclose(pooled["average_precision"][m], score["metrics"][m]["average_precision"])
           for m in MODELS):
        raise ValueError("reconstructed ranking disagrees with the registered scorecard")
    days = sorted({row["visit_group_id"] for row in predictions})
    earlier_predictions = {row["record_id"]: row for row in earlier["predictions"]}
    shared = [row for row in predictions if row["record_id"] in earlier_predictions]
    if any(row != earlier_predictions[row["record_id"]] for row in shared):
        raise ValueError("the shared predictions differ across the two frozen runs")
    by_year = {}
    for year in sorted(FORWARD_YEARS):
        observed = [row for row in records if row["visit_group_id"].startswith(year)]
        coverage = _coverage(observed, scored, cutoff)
        support = score["holdout_support_by_year"][year]
        if (coverage["scored_records"], coverage["scored_above_cutoff"]) != (
            support["samples"], support["higher_samples"]
        ):
            raise ValueError(f"year support differs from the registered scorecard: {year}")
        by_year[year] = {
            "coverage": coverage, "support": support, "meets_standalone_class_support": _supports_both_classes(support),
        }
    return {
        "schema_version": 1,
        "study": "Retrospective sensitivity of the frozen Lake Erie predictions",
        "manifest_sha256": manifest_digest,
        "forward_scorecard_sha256": score_digest,
        "pixel_receipt_sha256": pixel_digest,
        "scene_field_differences": scene_field_differences,
        "earlier_scorecard_sha256": earlier_digest,
        "pooled": pooled,
        "original_decision": score["decision"],
        "original_paired_visit_interval": score["paired_gain_interval"],
        "earlier_and_forward_shared_prediction_count": len(shared),
        "earlier_and_forward_shared_visit_count": len({row["visit_group_id"] for row in shared}),
        "by_year": by_year,
        "all_years_coverage": _coverage(records, scored, cutoff),
        "omit_one_date_descriptive": {
            day: _ranking([row for row in predictions if row["visit_group_id"] != day]) for day in days
        },
        "omit_one_year_descriptive": {
            year: _ranking([row for row in predictions if row["visit_group_id"][:4] != year])
            for year in sorted(FORWARD_YEARS)
        },
        "within_date_descriptive": _paired_rankings(predictions, days),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for argument in ("manifest", "pixels", "forward-scorecard", "earlier-scorecard", "output"):
        parser.add_argument(f"--{argument}", type=Path, required=True)
    args = parser.parse_args()
    result = analyze(args.manifest, args.pixels, args.forward_scorecard, args.earlier_scorecard)
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, indent=2, sort_keys=True, allow_nan=False)
        stream.write("\n")


if __name__ == "__main__":
    main()
