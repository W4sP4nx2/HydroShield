"""Materialize the frozen Lake Erie classification evidence at observation level."""

from __future__ import annotations

import argparse
from collections import Counter
from hashlib import sha256
import json
from math import isclose
from pathlib import Path

import numpy as np

from hydroshield.evaluation.lake_erie_chlorophyll_pilot import (
    FROZEN_PROBABILITY_THRESHOLD,
    _metrics,
    _scope,
    _spectral_feature,
)


ACTIVE_ROLES = {"development", "proposed_test"}
MODEL_NAMES = ("field_only", "field_and_imagery")
OBSERVATION_FIELDS = (
    "record_id",
    "site_id",
    "sample_coordinates_wgs84",
    "collected_at_utc",
    "visit_group_id",
    "spatial_group_id",
    "proposed_split",
    "field_measurements",
    "laboratory_outcomes",
    "lab_reported_at_utc",
    "catalogue_match_count",
)


def _bound_json(path: Path) -> tuple[dict, str]:
    payload = path.read_bytes()
    return json.loads(payload), sha256(payload).hexdigest()


def _target(row: dict, cutoff: float) -> bool | None:
    assay = row["laboratory_outcomes"]["extracted_chla"]
    if assay is None or assay["qualifier"] != "=" or assay["value"] is None or assay["value"] < 0:
        return None
    return assay["value"] > cutoff


def _join_row(row: dict, pixels: dict, prediction: dict | None, cutoff: float) -> dict:
    record_id = row["record_id"]
    role = row["proposed_split"]
    screened = row["quality_screened_scenes"]
    label = _target(row, cutoff)
    result = {
        **{field: row[field] for field in OBSERVATION_FIELDS},
        "arrival_at_utc": row.get("arrival_at_utc"),
        "departure_at_utc": row.get("departure_at_utc"),
        "source_csv_row": row.get("source_csv_row"),
        "coverage_scene_id": row["retained_imagery_scene_id"],
        "water_pixel_screen_pass_count": len(screened),
        "classification_target_above_cutoff": label,
        "scoring_imagery": None,
        "held_out_prediction": prediction,
    }
    if role not in ACTIVE_ROLES:
        disposition = "outside_frozen_roles"
    elif not screened:
        disposition = "water_pixel_screen_failed" if row["catalogue_match_count"] else "no_catalogue_match"
    else:
        extraction = pixels["records"][record_id]
        match = screened[0]
        scene = match["scene_id"]
        if scene != extraction["scene_id"]:
            raise ValueError(f"pixel receipt and frozen scene order differ for {record_id}")
        feature = _spectral_feature(extraction, pixels["scenes"][scene])
        result["scoring_imagery"] = {
            "scene_id": scene,
            "quality_matchup": match,
            "pixel_receipt_record_id": record_id,
            "spectral_feature": feature,
        }
        if feature is None:
            disposition = "invalid_spectral_feature"
        elif label is None:
            disposition = "no_exact_lab_reference"
        else:
            disposition = "used_for_development" if role == "development" else "scored_on_holdout"
    if (prediction is not None) != (disposition == "scored_on_holdout"):
        raise ValueError(f"held-out prediction coverage differs for {record_id}")
    if prediction is not None and (
        (prediction["site_id"], prediction["visit_group_id"], prediction["scene_id"], prediction["target"])
        != (row["site_id"], row["visit_group_id"], result["scoring_imagery"]["scene_id"], label)
    ):
        raise ValueError(f"held-out prediction lineage differs for {record_id}")
    return {**result, "classification_disposition": disposition}


def _verified_metrics(predictions: list[dict], scorecard: dict) -> dict:
    targets = [row["target"] for row in predictions]
    if not targets or any(not isinstance(y, bool) for y in targets):
        raise ValueError("expected a nonempty set of boolean test targets")
    labels = np.asarray(targets)
    metrics = {}
    for model in MODEL_NAMES:
        probability = np.asarray([row[f"{model}_probability"] for row in predictions], dtype=float)
        if not (np.isfinite(probability).all() and ((0 <= probability) & (probability <= 1)).all()):
            raise ValueError(f"invalid held-out probabilities for {model}")
        metrics[model] = _metrics(labels, probability)
    gain = metrics["field_and_imagery"]["average_precision"] - metrics["field_only"]["average_precision"]
    if metrics != scorecard["metrics"] or not isclose(gain, scorecard["average_precision_gain"]):
        raise ValueError("held-out predictions no longer reproduce the frozen metrics")
    return metrics


def join_evidence(manifest_path: Path, pixels_path: Path, scorecard_path: Path) -> dict:
    manifest, manifest_sha = _bound_json(manifest_path)
    pixels, pixels_sha = _bound_json(pixels_path)
    scorecard, scorecard_sha = _bound_json(scorecard_path)
    cutoff = manifest["classification_label_support"]["threshold_ug_per_l"]
    if (
        manifest["manifest_version"] != 4
        or scorecard["manifest_sha256"] != manifest_sha
        or pixels["manifest_sha256"] != manifest_sha
        or scorecard["pixel_receipt_sha256"] != pixels_sha
        or scorecard["target_cutoff_ug_per_l"] != cutoff
        or scorecard["probability_threshold"] != FROZEN_PROBABILITY_THRESHOLD
    ):
        raise ValueError("classification evidence must bind the frozen v4 inputs and cutoffs")

    source_rows = manifest["records"]
    source_ids = {row["record_id"] for row in source_rows}
    predicted = {row["record_id"]: row for row in scorecard["predictions"]}
    if len(source_ids) != len(source_rows) or len(predicted) != len(scorecard["predictions"]):
        raise ValueError("source and prediction record IDs must be unique")
    if not predicted.keys() <= source_ids:
        raise ValueError("a prediction is missing its source observation")
    expected_pixels = {
        row["record_id"] for row in source_rows
        if row["proposed_split"] in ACTIVE_ROLES and row["quality_screened_scenes"]
    }
    if pixels["records"].keys() != expected_pixels:
        raise ValueError("pixel records differ from the exact active-role sample set")

    rows = [_join_row(row, pixels, predicted.get(row["record_id"]), cutoff) for row in source_rows]
    used_by_role = {
        role: [
            {
                "site_id": row["site_id"], "visit_group_id": row["visit_group_id"],
                "scene_id": row["scoring_imagery"]["scene_id"], "target": row["classification_target_above_cutoff"],
            }
            for row in rows if row["proposed_split"] == role
            and row["classification_disposition"] in {"used_for_development", "scored_on_holdout"}
        ]
        for role in sorted(ACTIVE_ROLES)
    }
    cohorts = {role: _scope(used) for role, used in used_by_role.items()}
    if cohorts != scorecard["cohort"]:
        raise ValueError("joined cohort disagrees with the frozen scorecard")
    for key in ("site_id", "visit_group_id", "scene_id"):
        train, test = ({row[key] for row in used_by_role[role]} for role in ("development", "proposed_test"))
        if train & test:
            raise ValueError(f"classification cohorts share {key}")

    return {
        "schema_version": 1,
        "study_id": manifest["study_id"],
        "purpose": "retrospective classification evidence",
        "sources_sha256": {
            "lake_erie_manifest_v4": manifest_sha,
            "classification_pixel_receipt_v2": pixels_sha,
            "forward_classification_scorecard_v1": scorecard_sha,
        },
        "target": {"measured_field": "extracted_chla", "cutoff_ug_per_l": cutoff, "comparison": ">"},
        "scope": cohorts,
        "disposition_counts": dict(Counter(row["classification_disposition"] for row in rows)),
        "verified_holdout_metrics": _verified_metrics(scorecard["predictions"], scorecard),
        "reported_decision": scorecard["decision"],
        "scene_selection_rule": pixels["rule"],
        "scene_catalogue": pixels["scenes"],
        "records": rows,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("manifest", "pixels", "scorecard", "output"):
        parser.add_argument(f"--{name}", required=True, type=Path)
    args = parser.parse_args()
    result = join_evidence(args.manifest, args.pixels, args.scorecard)
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, indent=2, sort_keys=True, allow_nan=False)
        stream.write("\n")


if __name__ == "__main__":
    main()
