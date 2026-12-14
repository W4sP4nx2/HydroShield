"""Rebuild the historical water comparison and isolate the forward field-only cohort."""

from __future__ import annotations

from collections import Counter
from datetime import datetime
from hashlib import sha256
import json
from math import isfinite
from pathlib import Path

from hydroshield.evaluation.lake_erie_chlorophyll_pilot import evaluate
from hydroshield.evaluation.lake_erie_pilot_extension import build_historical_extension
from hydroshield.evaluation.lake_erie_pilot_manifest import FIELD_COLUMNS, TEST_STATIONS, TIMESTAMP_ZONE
from hydroshield.public_indicator_sources import WATER_QUALITY_RECEIPT, _read_pinned_receipt

MANIFEST = "LAKE_ERIE_PILOT_MANIFEST.v3.json"
PIXELS = "CLASSIFICATION_PIXELS.v2.json"


def verified_manifest(data_root: Path) -> tuple[dict, dict]:
    root = data_root.resolve(strict=True)
    expected, _ = _read_pinned_receipt(root, WATER_QUALITY_RECEIPT)
    manifest = (root / WATER_QUALITY_RECEIPT[0]).with_name(MANIFEST).resolve(strict=True)
    if not manifest.is_relative_to(root):
        raise ValueError("Lake Erie manifest outside the data workspace")
    raw = manifest.read_bytes()
    if sha256(raw).hexdigest() != expected["manifest_sha256"]:
        raise ValueError("Lake Erie development and reserve manifest differs from the frozen comparison")
    return json.loads(raw), expected


def replay_water(data_root: Path) -> dict:
    """Rebuild NOAA visits, match screened scenes, refit both original logistic models."""
    manifest, expected = verified_manifest(data_root)
    root = (data_root / WATER_QUALITY_RECEIPT[0]).parent
    pixels = root / PIXELS
    if not pixels.resolve().is_relative_to(root.resolve()) or (
        sha256(pixels.read_bytes()).hexdigest() != expected["pixel_receipt_sha256"]
    ):
        raise ValueError("Lake Erie pixel receipt differs from the frozen comparison")
    rebuilt = build_historical_extension(
        root.parent / "lake-erie-2020-21-pilot-v1",
        root.parent / "lake-erie-2018-22-pilot-v2",
        root,
    )
    if rebuilt != manifest:
        raise ValueError("Raw NOAA visit replay differs from the frozen manifest")
    report = evaluate(root / MANIFEST, pixels)
    if report != expected:
        raise ValueError("Lake Erie model replay differs from the frozen comparison")
    cases = {row["record_id"]: row for row in manifest["records"]}
    timings = []
    for prediction in report["predictions"]:
        row = cases[prediction["record_id"]]
        image_time = datetime.fromisoformat(row["quality_screened_scenes"][0]["acquired_utc"])
        collection_time = datetime.fromisoformat(row["collected_at_utc"])
        timings.append((image_time - collection_time).total_seconds())
    return {
        "parity": True, "receipt_sha256": WATER_QUALITY_RECEIPT[1],
        "manifest_sha256": report["manifest_sha256"],
        "pixel_receipt_sha256": report["pixel_receipt_sha256"],
        "metrics": report["metrics"], "constant_score_ap": report["test_prevalence"],
        "paired_interval": report["paired_gain_interval"]["interval"],
        "decision": report["decision"], "holdout_count": len(timings),
        "images_acquired_after_sampling": sum(delta > 0 for delta in timings),
        "maximum_acquisition_lag_minutes": round(max(timings) / 60, 2),
        "delivery_time_verified": False,
    }


def _exact(observation: dict | None, unit: str) -> float | None:
    if observation is None or observation["qualifier"] != "=":
        return None
    value = observation["value"]
    if observation["unit"] != unit or type(value) not in (int, float) or not isfinite(value):
        raise ValueError("Expected finite measurements with registered Lake Erie units")
    if unit != "degC" and value < 0:
        raise ValueError("Unexpected negative concentration or turbidity")
    return value


def field_cohorts(manifest: dict, comparison: dict) -> tuple[dict, dict]:
    """Use complete cases, preserving whole dates and the existing geography split."""
    cutoff = comparison["target_cutoff_ug_per_l"]
    if cutoff != manifest["classification_label_support"]["threshold_ug_per_l"]:
        raise ValueError("Research threshold differs from the paired development threshold")
    seen_dates = {p["visit_group_id"] for p in comparison["predictions"]}
    splits = {"base": [], "adapt": [], "forward": []}
    identifiers = set()
    excluded = Counter()
    for row in manifest["records"]:
        role = row["proposed_split"]
        if role == "excluded_combination":
            excluded["excluded_station_year"] += 1
            continue
        identifier = row["record_id"]
        if identifier in identifiers:
            raise ValueError("Repeated NOAA record identifier")
        identifiers.add(identifier)
        date = row["visit_group_id"]
        when = datetime.fromisoformat(row["collected_at_utc"])
        if when.tzinfo is None or date != when.astimezone(TIMESTAMP_ZONE).date().isoformat():
            raise ValueError("Sampling date and visit group disagree")
        year = int(date[:4])
        reserved = row["site_id"] in TEST_STATIONS
        if role == "development" and not reserved and 2018 <= year <= 2020:
            split = "adapt" if year == 2020 else "base"
        elif role == "proposed_test" and reserved and year in (2017, 2021, 2022):
            if year == 2017:
                excluded["pre_development_year"] += 1
                continue
            if date in seen_dates:
                excluded["prior_imagery_comparison_date"] += 1
                continue
            split = "forward"
        else:
            raise ValueError("Station or year violates the Lake Erie split")
        target = _exact(row["laboratory_outcomes"]["extracted_chla"], "ug/L")
        values = [_exact(row["field_measurements"][key], unit) for key, unit in FIELD_COLUMNS.items()]
        if target is None or None in values:
            excluded[f"{split}_missing_or_censored"] += 1
            continue
        splits[split].append({
            "id": identifier, "date": date, "site": row["site_id"],
            "values": values, "target": target > cutoff,
        })
    return splits, dict(excluded)
