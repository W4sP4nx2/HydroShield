"""Bind NOAA western Lake Erie samples to a frozen image-coverage pilot."""

from __future__ import annotations

import argparse
from collections import defaultdict
import csv
from datetime import UTC, datetime
import json
from math import isfinite
from pathlib import Path
from zoneinfo import ZoneInfo

from hydroshield.pipelines.prepare_satellite_context import sha256_file


TIMESTAMP_ZONE = ZoneInfo("America/Detroit")
TEST_STATIONS = frozenset({"WE6", "WE9"})
RESULTS = "noaa-glerl-erie-habs-field-sampling-results-2020-2021.csv"
DICTIONARY = "noaa-glerl-erie-habs-field-sampling-data-dictionary-2020-2021.csv"
STATIONS = "noaa-glerl-erie-habs-field-sampling-master-coordinates-2020-2021.csv"
FIELD_COLUMNS = {"turbidity": "NTU", "ctd_temp": "degC", "ctd_dissolved_oxygen": "mg/L"}
LAB_COLUMNS = ("extracted_chla", "dissolved_microcystin", "particulate_microcystin")


def _observation(raw: str, unit: str) -> dict | None:
    if not raw:
        return None
    qualifier = raw[0] if raw.startswith(("<", ">")) else "="
    value = float(raw if qualifier == "=" else raw[1:].strip())
    if not isfinite(value):
        raise ValueError("non-finite measurement in NOAA results")
    return {"value": value, "qualifier": qualifier, "unit": unit}


def _split(year: int, site: str) -> str:
    if year == 2020 and site not in TEST_STATIONS:
        return "development"
    if year == 2021 and site in TEST_STATIONS:
        return "proposed_test"
    return "excluded_combination"


def _quality_matches(root: Path) -> dict:
    matches = defaultdict(list)
    for scene_id, evidence in json.loads((root / "site-scl-probes.json").read_bytes()).items():
        acquired = datetime.fromisoformat(evidence["acquired_utc"])
        for probe in evidence.get("observations", []):
            sample_at = datetime.fromisoformat(probe["sample_utc"])
            seconds = abs((acquired - sample_at).total_seconds())
            if seconds > 10_800:
                raise ValueError("quality probe exceeds the three-hour matching window")
            pixels = probe["scl_pixels"]
            if pixels is None:
                continue
            if len(pixels) != 3 or any(len(row) != 3 for row in pixels):
                raise ValueError("expected a native 3 by 3 SCL probe")
            valid = sum(value == 6 for row in pixels for value in row)
            if pixels[1][1] == 6 and valid >= 5:
                matches[probe["source_csv_row"]].append({
                    "scene_id": scene_id, "station": probe["station"],
                    "sample_utc": probe["sample_utc"], "acquired_utc": acquired.isoformat(),
                    "seconds_apart": seconds, "water_pixels_in_3x3": valid,
                })
    return matches


def build_manifest(root: Path) -> dict:
    inventory = json.loads((root / "inputs.json").read_bytes())
    for name, digest in inventory.items():
        path = root / name
        if path.parent != root or path.resolve().parent != root.resolve() or sha256_file(path) != digest:
            raise ValueError(f"pilot snapshot hash or path mismatch: {name}")
    required = {RESULTS, DICTIONARY, STATIONS, "candidate-discovery.json", "site-scl-probes.json", "matched-imagery.json"}
    if not required <= inventory.keys():
        raise ValueError("pilot snapshot is missing data, provenance or imagery inputs")

    with (root / STATIONS).open(newline="") as stream:
        station_ref = {row["station"]: [float(row["long"]), float(row["lat"])]
                       for row in csv.DictReader(stream)}
    quality = _quality_matches(root)
    imagery = json.loads((root / "matched-imagery.json").read_bytes())
    if any(inventory.get(asset["path"]) != asset["sha256"] for asset in imagery["assets"]):
        raise ValueError("retained imagery differs from the snapshot inventory")
    discovery = json.loads((root / "candidate-discovery.json").read_bytes())
    candidates = {(record["station"], record["sample_utc"]): record["catalogue_candidates"]
                  for record in discovery["samples"]}

    records = []
    identifiers = set()
    with (root / RESULTS).open(newline="") as stream:
        for number, row in enumerate(csv.DictReader(stream), start=2):
            if row["sample_depth_category"] != "Surface":
                continue
            site = row["station_name"]
            local = datetime.strptime(row["date"] + " " + row["time"], "%m/%d/%Y %H:%M").replace(tzinfo=TIMESTAMP_ZONE)
            collected = local.astimezone(UTC).isoformat()
            if (site, collected) in identifiers:
                raise ValueError("duplicate surface sample station and time")
            identifiers.add((site, collected))
            coords = [float(row["lon"]), float(row["lat"])] if row["lon"] and row["lat"] else None
            if coords and not (-180 <= coords[0] <= 180 and -90 <= coords[1] <= 90):
                raise ValueError("invalid measured coordinate")
            matches = sorted(quality.get(number, ()), key=lambda item: (
                -item["water_pixels_in_3x3"], item["seconds_apart"], item["scene_id"]))
            if any((item["station"], item["sample_utc"]) != (site, collected) for item in matches):
                raise ValueError("image quality observation refers to a different sample")
            retained = number in imagery["source_csv_rows"]
            if retained and not any(item["scene_id"] == imagery["scene_id"] for item in matches):
                raise ValueError("retained imagery does not pass the site/time screen")
            records.append({
                "record_id": f"ncei:0254720:1.1:csv:{number}",
                "site_id": site,
                "station_reference_wgs84": station_ref[site],
                "sample_coordinates_wgs84": coords,
                "collected_at_utc": collected,
                "visit_group_id": local.date().isoformat(),
                "spatial_group_id": "maumee_nearshore" if site in TEST_STATIONS else "other_archive_stations",
                "proposed_split": _split(local.year, site),
                "field_measurements": {key: _observation(row[key], unit) for key, unit in FIELD_COLUMNS.items()},
                "laboratory_outcomes": {key: _observation(row[key], "ug/L") for key in LAB_COLUMNS},
                "lab_reported_at_utc": None,
                "task_labels": {},
                "catalogue_match_count": len(candidates.get((site, collected), ())),
                "quality_screened_scenes": matches,
                "retained_imagery_scene_id": imagery["scene_id"] if retained else None,
            })

    coverage = {}
    for role in ("development", "proposed_test"):
        rows = [row for row in records if row["proposed_split"] == role]
        located = [row for row in rows if row["catalogue_match_count"]]
        clear = [row for row in rows if row["quality_screened_scenes"]]
        coverage[role] = {
            "catalogue_matched_samples": len(located),
            "catalogue_matched_days": len({row["visit_group_id"] for row in located}),
            "quality_matched_samples": len(clear),
            "quality_matched_days": len({row["visit_group_id"] for row in clear}),
        }
    return {
        "manifest_version": 1,
        "study_id": "western-lake-erie-public-evidence-pilot",
        "status": "HOLD_FOR_SPATIALLY_HELD_OUT_EVALUATION",
        "source": {
            "accession": "0254720", "version": "1.1", "results_file": RESULTS,
            "results_sha256": inventory[RESULTS], "clock": "America/Detroit",
            "reference": "https://doi.org/10.25921/11da-3x54",
        },
        "snapshot_sha256": sha256_file(root / "inputs.json"),
        "coverage": coverage,
        "retained_imagery": imagery,
        "metrics": dict.fromkeys(("classification", "segmentation", "anomaly", "rag")),
        "records": records,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    manifest = build_manifest(args.snapshot)
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(manifest, stream, sort_keys=True, indent=2, allow_nan=False)
        stream.write("\n")


if __name__ == "__main__":
    main()
