"""Evaluate the frozen Lake Erie field versus field-and-imagery comparison."""

from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path

import numpy as np

from hydroshield.evaluation.lake_erie_pilot_manifest import FIELD_COLUMNS, TEST_STATIONS
from hydroshield.pipelines.prepare_satellite_context import sha256_file


FROZEN_PROBABILITY_THRESHOLD = 0.5
MIN_AP_GAIN = 0.05
BOOTSTRAP_REPLICATES = 2_000
FORWARD_YEARS = frozenset({"2021", "2022", "2026"})


def _spectral_feature(extraction: dict, bands: dict) -> float | None:
    if extraction["status"] != "sampled":
        return None
    red = np.asarray(extraction["red_dn"], dtype=float)
    if red.shape != (2, 2):
        raise ValueError("expected four red pixels within the red-edge cell")
    advertised = [band["offset"] for band in (bands["red"], bands["rededge"])]
    if any(advertised) and bands["boa_offset_already_applied"] is not True:
        raise ValueError("unverified nonzero reflectance offset for a legacy Earth Search scene")
    # Earth Search's harmonized COG samples already include the indicated correction.
    red_mean = float(red.mean() * bands["red"]["scale"])
    rededge = float(extraction["rededge_dn"] * bands["rededge"]["scale"])
    if not (np.isfinite(red_mean) and np.isfinite(rededge) and min(red_mean, rededge) >= 0):
        return None
    total = rededge + red_mean
    return (rededge - red_mean) / total if total > 0 else None


def _scope(rows: list[dict]) -> dict:
    truth = [row for row in rows if row["target"]]
    other = [row for row in rows if not row["target"]]
    return {
        "samples": len(rows),
        "stations": sorted({row["site_id"] for row in rows}),
        "visit_count": len({row["visit_group_id"] for row in rows}),
        "higher_samples": len(truth),
        "lower_or_equal_samples": len(other),
        "higher_visit_count": len({row["visit_group_id"] for row in truth}),
        "lower_or_equal_visit_count": len({row["visit_group_id"] for row in other}),
    }


def _supports_both_classes(scope: dict) -> bool:
    return (
        scope["higher_samples"] >= 4 and scope["lower_or_equal_samples"] >= 4
        and scope["higher_visit_count"] >= 2 and scope["lower_or_equal_visit_count"] >= 2
    )


def _metrics(y: np.ndarray, probability: np.ndarray) -> dict:
    from sklearn.metrics import average_precision_score, precision_score, recall_score

    selected = probability >= FROZEN_PROBABILITY_THRESHOLD
    return {
        "average_precision": float(average_precision_score(y, probability)),
        "precision_at_threshold": float(precision_score(y, selected, zero_division=0)),
        "recall_at_threshold": float(recall_score(y, selected, zero_division=0)),
        "selected": int(selected.sum()),
        "true_positive": int((selected & y).sum()),
    }


def _gain_interval(y: np.ndarray, baseline: np.ndarray, fused: np.ndarray, visits: list[str]) -> dict:
    from sklearn.metrics import average_precision_score

    groups = np.asarray(visits)
    by_date = [np.flatnonzero(groups == date) for date in sorted(set(visits))]
    random = np.random.default_rng(42)
    gains = []
    for _ in range(BOOTSTRAP_REPLICATES):
        chosen = random.integers(0, len(by_date), size=len(by_date))
        index = np.concatenate([by_date[i] for i in chosen])
        if np.unique(y[index]).size == 2:
            gains.append(
                average_precision_score(y[index], fused[index])
                - average_precision_score(y[index], baseline[index])
            )
    return {
        "method": "paired visit-date block percentile bootstrap",
        "level": 0.95,
        "resamples": BOOTSTRAP_REPLICATES,
        "valid_resamples": len(gains),
        "interval": np.quantile(gains, [0.025, 0.975]).tolist() if gains else None,
    }


def evaluate(manifest_path: Path, pixels_path: Path) -> dict:
    from sklearn.impute import SimpleImputer
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler

    manifest_hash = sha256_file(manifest_path)
    manifest = json.loads(manifest_path.read_bytes())
    pixels = json.loads(pixels_path.read_bytes())
    manifest_version = manifest["manifest_version"]
    if (
        manifest_version not in {3, 4} or pixels["schema_version"] != 2
        or pixels["manifest_sha256"] != manifest_hash
        or not manifest["coverage_gate_passed"]
        or manifest["classification_label_support"]["status"] != "PASSED"
    ):
        raise ValueError("classification needs an admitted manifest and its exact pixel receipt")
    if manifest_version == 4 and any(
        row["site_id"] not in TEST_STATIONS or row["visit_group_id"][:4] not in FORWARD_YEARS
        for row in manifest["records"] if row["proposed_split"] == "proposed_test"
    ):
        raise ValueError("forward holdout requires reserved stations and forward visit years")
    cutoff = manifest["classification_label_support"]["threshold_ug_per_l"]
    expected = {
        row["record_id"] for row in manifest["records"]
        if row["proposed_split"] in {"development", "proposed_test"} and row["quality_screened_scenes"]
    }
    if set(pixels["records"]) != expected:
        raise ValueError("pixel receipt is missing selected samples or includes extras")

    qualified = {"development": [], "proposed_test": []}
    exclusions: Counter[str] = Counter()
    for row in manifest["records"]:
        identifier = row["record_id"]
        if identifier not in expected:
            continue
        recorded = pixels["records"][identifier]
        scene = row["quality_screened_scenes"][0]["scene_id"]
        if recorded["scene_id"] != scene:
            raise ValueError(f"pixel receipt differs from the frozen scene for {identifier}")
        index = _spectral_feature(recorded, pixels["scenes"][scene])
        if index is None:
            exclusions[f"{row['proposed_split']}:invalid_spectral_feature"] += 1
            continue
        lab = row["laboratory_outcomes"]["extracted_chla"]
        if lab is None or lab["qualifier"] != "=" or lab["value"] < 0:
            exclusions[f"{row['proposed_split']}:no_exact_lab_reference"] += 1
            continue
        field = []
        for name in FIELD_COLUMNS:
            measurement = row["field_measurements"][name]
            field.append(measurement["value"] if measurement and measurement["qualifier"] == "=" else np.nan)
        qualified[row["proposed_split"]].append({
            "record_id": identifier, "site_id": row["site_id"], "scene_id": scene,
            "visit_group_id": row["visit_group_id"], "field": field, "spectral_index": index,
            "target": lab["value"] > cutoff,
        })

    development, test = qualified["development"], qualified["proposed_test"]
    scopes = {role: _scope(rows) for role, rows in qualified.items()}
    for field in ("site_id", "scene_id", "visit_group_id"):
        if {row[field] for row in development} & {row[field] for row in test}:
            raise ValueError(f"development and holdout share a {field}")
    forward_years = FORWARD_YEARS if manifest_version == 4 else {"2021", "2022"}
    forward = _scope([row for row in test if row["visit_group_id"][:4] in forward_years])
    report = {
        "schema_version": 1, "manifest_sha256": manifest_hash, "pixel_receipt_sha256": sha256_file(pixels_path),
        "target_cutoff_ug_per_l": cutoff, "probability_threshold": FROZEN_PROBABILITY_THRESHOLD,
        "spectral_calibration": pixels["calibration"],
        "cohort": scopes, "forward_time_subset": forward, "exclusions": dict(exclusions),
        "decision": "HOLD_INSUFFICIENT_PAIRED_SUPPORT",
    }
    if manifest_version == 4:
        report["holdout_support_by_year"] = {
            year: _scope([row for row in test if row["visit_group_id"][:4] == year])
            for year in sorted(FORWARD_YEARS)
        }
    if (
        not all(_supports_both_classes(scope) for scope in scopes.values())
        or scopes["development"]["visit_count"] < 6
        or len(scopes["development"]["stations"]) < 4
        or scopes["proposed_test"]["visit_count"] < 4
        or len(scopes["proposed_test"]["stations"]) < 2
    ):
        return report

    dev_x = np.asarray([row["field"] + [row["spectral_index"]] for row in development])
    test_x = np.asarray([row["field"] + [row["spectral_index"]] for row in test])
    dev_y = np.asarray([row["target"] for row in development], dtype=bool)
    test_y = np.asarray([row["target"] for row in test], dtype=bool)
    predictors = {}
    for name, columns in (("field_only", slice(0, -1)), ("field_and_imagery", slice(None))):
        model = make_pipeline(SimpleImputer(strategy="median"), StandardScaler(), LogisticRegression(C=1, max_iter=1000))
        model.fit(dev_x[:, columns], dev_y)
        predictors[name] = model.predict_proba(test_x[:, columns])[:, 1]
    baseline, fused = predictors["field_only"], predictors["field_and_imagery"]
    baseline_score, fused_score = _metrics(test_y, baseline), _metrics(test_y, fused)
    gain = fused_score["average_precision"] - baseline_score["average_precision"]
    interval = _gain_interval(test_y, baseline, fused, [row["visit_group_id"] for row in test])
    proceed = gain >= MIN_AP_GAIN and interval["interval"] is not None and interval["interval"][0] > 0
    return {
        **report, "minimum_average_precision_gain": MIN_AP_GAIN, "test_prevalence": float(test_y.mean()),
        "metrics": {"field_only": baseline_score, "field_and_imagery": fused_score},
        "average_precision_gain": gain, "paired_gain_interval": interval,
        "decision": "ADVANCE_TO_OFFLINE_REPLICATION" if proceed else "HOLD_NO_DEMONSTRATED_IMAGERY_GAIN",
        "forward_time_score_status": "PENDING_CLASS_SUPPORT" if not _supports_both_classes(forward) else "SUPPORTED_SUBSET",
        "predictions": [
            {key: row[key] for key in ("record_id", "site_id", "scene_id", "visit_group_id", "target")}
            | {"field_only_probability": float(p0), "field_and_imagery_probability": float(p1)}
            for row, p0, p1 in zip(test, baseline, fused, strict=True)
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--pixels", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = evaluate(args.manifest, args.pixels)
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, sort_keys=True, indent=2, allow_nan=False)
        stream.write("\n")


if __name__ == "__main__":
    main()
