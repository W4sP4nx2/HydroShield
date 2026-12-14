"""Replay the Lake Erie coverage extension without fitting or scoring models."""

from __future__ import annotations

import argparse
import csv
from datetime import UTC, datetime
import json
from statistics import quantiles
from pathlib import Path

from hydroshield.evaluation.lake_erie_pilot_manifest import (
    FIELD_COLUMNS, LAB_COLUMNS, TEST_STATIONS, TIMESTAMP_ZONE,
    _observation, _quality_matches, build_manifest,
)
from hydroshield.pipelines.prepare_satellite_context import sha256_file


SOURCES = {
    2018: ("0187718", "2.2", "lake_erie_habs_field_sampling_results_2012_2018_v2.csv"),
    2019: ("0209116", "1.1", "lake_erie_habs_field_sampling_results_2019.csv"),
    2022: ("0292222", "1.1", "noaa-glerl-erie-habs-field-sampling-results-2022.csv"),
}
MODERN_COLUMNS = ("date", "station_name", "sample_depth_category", "time", "lat", "lon")
HISTORICAL_COLUMNS = (
    "Date", "Site", "Sample Depth (category)", "Local Time (Eastern Time Zone)",
    "Latitude (decimal deg)", "Longitude (decimal deg)",
)
HISTORICAL_VALUE_COLUMNS = {
    "turbidity": "Turbidity (NTU)",
    "ctd_temp": "CTD Temperature (°C)",
    "ctd_dissolved_oxygen": "CTD Dissolved Oxygen (mg/L)",
    "extracted_chla": "Extracted Chlorophyll a (µg/L)",
    "dissolved_microcystin": "Dissolved Microcystin (µg/L)",
    "particulate_microcystin": "Particulate Microcystin (µg/L)",
}
ROLES = ("development", "proposed_test")


def _snapshot_hashes(root: Path) -> dict[str, str]:
    hashes = json.loads((root / "inputs.json").read_bytes())
    if hashes.get("scope.json") is None:
        raise ValueError("missing extension scope")
    for name, digest in hashes.items():
        relative = Path(name)
        full = root / relative
        if (
            relative.is_absolute() or ".." in relative.parts
            or not full.resolve().is_relative_to(root.resolve())
            or sha256_file(full) != digest
        ):
            raise ValueError(f"extension snapshot hash or path mismatch: {name}")
    return hashes


def _season_records(root: Path, year: int, hashes: dict) -> list[dict]:
    accession, version, filename = SOURCES[2018 if year == 2017 else year]
    expected_names = {filename, "site-scl-probes.json", "catalogue-requests.json", "candidate-index.json"}
    if not all(f"{year}/{name}" in hashes for name in expected_names):
        raise ValueError(f"season is missing frozen inputs: {year}")
    historical = year < 2020
    date, site, depth, time, lat, lon = HISTORICAL_COLUMNS if historical else MODERN_COLUMNS
    folder = root / str(year)
    quality = _quality_matches(folder)
    candidates = json.loads((folder / "candidate-index.json").read_bytes())
    catalogue = json.loads((folder / "catalogue-requests.json").read_bytes())
    probes = json.loads((folder / "site-scl-probes.json").read_bytes())
    if not catalogue or not all(f"{year}/{name}" in hashes for name in catalogue):
        raise ValueError(f"season is missing archived catalogue pages: {year}")
    if set(candidates) != set(probes):
        raise ValueError(f"candidate and raster scene inventories differ: {year}")
    candidate_rows = {number for numbers in candidates.values() for number in numbers}
    candidate_counts: dict[int, int] = {}
    for numbers in candidates.values():
        for number in numbers:
            candidate_counts[number] = candidate_counts.get(number, 0) + 1
    rows = []
    scoped_rows = set()
    with (folder / filename).open(encoding="cp1252", newline="") as stream:
        for line, raw in enumerate(csv.DictReader(stream), start=2):
            if raw[depth] != "Surface":
                continue
            day = datetime.strptime(raw[date], "%m/%d/%Y")
            station = raw[site]
            test_site = station in TEST_STATIONS
            if day.year != year or test_site != (year in {2017, 2022}):
                continue
            at = None
            if raw[time]:
                at = datetime.strptime(f"{raw[date]} {raw[time]}", "%m/%d/%Y %H:%M")
                at = at.replace(tzinfo=TIMESTAMP_ZONE).astimezone(UTC).isoformat()
            coordinates = [float(raw[lon]), float(raw[lat])] if raw[lon] and raw[lat] else None
            candidate_scenes = sorted(quality.get(line, ()), key=lambda item: (
                -item["water_pixels_in_3x3"], item["seconds_apart"], item["scene_id"]))
            if any(
                item["station"] != station or item["sample_utc"] != at or coordinates is None
                or line not in candidates[item["scene_id"]]
                for item in candidate_scenes
            ):
                raise ValueError("raster evidence refers to a different station, sample or scene")
            values = {key: raw[column] for key, column in HISTORICAL_VALUE_COLUMNS.items()} if historical else raw
            scoped_rows.add(line)
            rows.append({
                "record_id": f"ncei:{accession}:{version}:csv:{line}",
                "site_id": station,
                "sample_coordinates_wgs84": coordinates,
                "collected_at_utc": at,
                "visit_group_id": day.date().isoformat(),
                "spatial_group_id": "maumee_nearshore" if test_site else "other_archive_stations",
                "proposed_split": "proposed_test" if test_site else "development",
                "field_measurements": {key: _observation(values[key].strip(), unit) for key, unit in FIELD_COLUMNS.items()},
                "laboratory_outcomes": {key: _observation(values[key].strip(), "ug/L") for key in LAB_COLUMNS},
                "lab_reported_at_utc": None,
                "task_labels": {},
                "catalogue_match_count": candidate_counts.get(line, 0),
                "quality_screened_scenes": candidate_scenes,
                "retained_imagery_scene_id": None,
            })
    if not candidate_rows <= scoped_rows:
        raise ValueError(f"catalogue candidates refer to excluded samples: {year}")
    return rows


def _coverage(records: list[dict]) -> dict:
    summary = {}
    for role in ROLES:
        eligible = [record for record in records if record["proposed_split"] == role]
        catalogue = [record for record in eligible if record["catalogue_match_count"]]
        quality = [record for record in eligible if record["quality_screened_scenes"]]
        summary[role] = {
            "catalogue_matched_samples": len(catalogue),
            "catalogue_matched_days": sorted({record["visit_group_id"] for record in catalogue}),
            "quality_matched_samples": len(quality),
            "quality_matched_days": sorted({record["visit_group_id"] for record in quality}),
            "quality_matched_stations": sorted({record["site_id"] for record in quality}),
        }
    return summary


def _label_support(records: list[dict]) -> dict:
    """Check outcome denominators using a cutoff derived from development only."""
    paired = {role: [] for role in ROLES}
    for row in records:
        role = row["proposed_split"]
        assay = row["laboratory_outcomes"]["extracted_chla"]
        if (
            role in paired and row["quality_screened_scenes"] and assay is not None
            and assay["qualifier"] == "=" and assay["value"] >= 0
        ):
            paired[role].append((assay["value"], row["visit_group_id"]))
    if len(paired["development"]) < 2:
        return {"status": "INSUFFICIENT_EXACT_DEVELOPMENT_ASSAYS"}
    cutoff = quantiles([value for value, _ in paired["development"]], n=4, method="inclusive")[2]
    classes = {}
    enough = True
    for role, values in paired.items():
        classes[role] = {}
        for name, above in (("higher", True), ("lower_or_equal", False)):
            dates = [day for value, day in values if (value > cutoff) == above]
            classes[role][name] = {"sample_count": len(dates), "visit_count": len(set(dates))}
            enough = enough and len(dates) >= 4 and len(set(dates)) >= 2
    return {
        "status": "PASSED" if enough else "INSUFFICIENT_CLASS_REPRESENTATION",
        "threshold_ug_per_l": cutoff,
        "threshold_basis": "inclusive 75th percentile of exact, nonnegative, image-paired development assays",
        "class_support": classes,
    }


def build_extension(base: Path, extension: Path) -> dict:
    hashes = _snapshot_hashes(extension)
    prior = build_manifest(base)
    scope = json.loads((extension / "scope.json").read_bytes())
    if scope["base_snapshot_sha256"] != prior["snapshot_sha256"]:
        raise ValueError("extension does not bind the tested pilot snapshot")
    records = list(prior["records"])
    for year in SOURCES:
        records.extend(_season_records(extension, year, hashes))
    identities = [(r["site_id"], r["collected_at_utc"]) for r in records if r["collected_at_utc"] is not None]
    if len(set(identities)) != len(identities):
        raise ValueError("duplicate station-time record in pilot extension")
    coverage = _coverage(records)
    development, holdout = (coverage[role] for role in ROLES)
    coverage_gate = (
        len(development["quality_matched_days"]) >= 6
        and len(development["quality_matched_stations"]) >= 4
        and len(holdout["quality_matched_days"]) >= 4
        and set(holdout["quality_matched_stations"]) == TEST_STATIONS
    )
    return {
        **prior, "manifest_version": 2, "coverage": coverage, "records": records,
        "extension_snapshot_sha256": sha256_file(extension / "inputs.json"),
        "extension_scope": scope,
        "coverage_gate_passed": coverage_gate,
        "classification_label_support": _label_support(records) if coverage_gate else {"status": "COVERAGE_PENDING"},
    }


def build_historical_extension(base: Path, extension: Path, historical: Path) -> dict:
    prior = build_extension(base, extension)
    hashes = _snapshot_hashes(historical)
    scope = json.loads((historical / "scope.json").read_bytes())
    if scope["base_extension_sha256"] != prior["extension_snapshot_sha256"]:
        raise ValueError("historical holdout references a different pilot extension")
    added = _season_records(historical, 2017, hashes)
    records = [*prior["records"], *added]
    previous_visits = {row["visit_group_id"] for row in prior["records"]}
    if any(row["visit_group_id"] in previous_visits for row in added):
        raise ValueError("historical and existing visit groups overlap")
    labels = _label_support(records)
    if labels["threshold_ug_per_l"] != prior["classification_label_support"]["threshold_ug_per_l"]:
        raise ValueError("historical holdout changed the development-only threshold")
    return {
        **prior, "manifest_version": 3, "records": records, "coverage": _coverage(records),
        "historical_snapshot_sha256": sha256_file(historical / "inputs.json"),
        "historical_scope": scope, "classification_label_support": labels,
        "forward_holdout_coverage": prior["coverage"]["proposed_test"],
        "forward_holdout_label_support": prior["classification_label_support"]["class_support"]["proposed_test"],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, required=True)
    parser.add_argument("--extension", type=Path, required=True)
    parser.add_argument("--historical", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = (
        build_historical_extension(args.base, args.extension, args.historical)
        if args.historical is not None else build_extension(args.base, args.extension)
    )
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, sort_keys=True, indent=2, allow_nan=False)
        stream.write("\n")


if __name__ == "__main__":
    main()
