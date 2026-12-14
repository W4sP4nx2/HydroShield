"""Attribute missing forward Lake Erie imagery using the frozen catalogue and pixel receipts."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import datetime
from hashlib import sha256
import json
from math import isclose
from pathlib import Path
from urllib.parse import parse_qs, urlparse


SCL_CLOUD = {8, 9, 10}
SCL_WATER = 6
MAX_SECONDS = 3 * 60 * 60
SCL_REFERENCE = "https://documentation.dataspace.copernicus.eu/APIs/SentinelHub/Data/S2L2A.html#units"


def _read(path: Path) -> tuple[dict, str]:
    payload = path.read_bytes()
    return json.loads(payload), sha256(payload).hexdigest()


def _attribute(
    catalogue_scene_count: int, station_candidate_count: int, centers: list[int], qualified: list[str],
) -> str:
    if qualified:
        return "imagery_qualified"
    if not catalogue_scene_count:
        return "no_scene_in_archived_search"
    if not station_candidate_count:
        return "no_station_candidate"
    if not centers:
        return "no_sampled_station_window"
    if all(code in SCL_CLOUD for code in centers):
        return "all_sampled_centers_cloud_coded"
    if all(code == 0 for code in centers):
        return "all_sampled_centers_no_data"
    return "mixed_or_other_water_screen_failure"


def _audit_row(row: dict, catalogue: dict, observations: dict) -> dict:
    payload = catalogue[row["visit_group_id"]]
    request = parse_qs(urlparse(payload["request"]).query)
    xmin, ymin, xmax, ymax = map(float, request["bbox"][0].split(","))
    lon, lat = row["sample_coordinates_wgs84"]
    if not (xmin <= lon <= xmax and ymin <= lat <= ymax):
        raise ValueError("a reserve-station sample falls outside the archived search area")
    items = payload["response"]["features"]
    features = {item["id"]: item for item in items}
    if len(features) != len(items):
        raise ValueError("scene IDs in an archived search must be unique")
    candidates = observations[row["source_csv_row"]]
    if len(candidates) != row["catalogue_match_count"] or not candidates.keys() <= features.keys():
        raise ValueError("station-level candidates differ from the frozen catalogue evidence")
    arrival = datetime.fromisoformat(row["arrival_at_utc"])
    departure = datetime.fromisoformat(row["departure_at_utc"])
    if arrival > departure:
        raise ValueError("station visit ends before it begins")
    qualified, centers, windows = [], [], []
    for scene, candidate in sorted(candidates.items()):
        acquired = datetime.fromisoformat(features[scene]["properties"]["datetime"])
        gap = max(abs((acquired - t).total_seconds()) for t in (arrival, departure))
        if candidate["site"] != row["site_id"] or gap > MAX_SECONDS:
            raise ValueError("candidate does not match the original station and visit window")
        status = candidate["status"]
        grid = candidate.get("scl_pixels")
        center = None
        water = None
        if status == "outside_grid":
            if grid is not None:
                raise ValueError("an outside-grid observation cannot have a sampled window")
        else:
            if (
                status not in {"qualified", "not_clear_water"}
                or not isinstance(grid, list) or len(grid) != 3 or any(len(r) != 3 for r in grid)
            ):
                raise ValueError("expected a documented status and native 3 by 3 scene window")
            if any(type(p) is not int or not 0 <= p <= 11 for r in grid for p in r):
                raise ValueError("invalid sentinel scene classification code")
            if not isclose(gap, candidate["worst_seconds"], abs_tol=0.001):
                raise ValueError("archived acquisition and visit timestamps disagree")
            center = grid[1][1]
            centers.append(center)
            water = sum(value == SCL_WATER for r in grid for value in r)
            passes = center == SCL_WATER and water >= 5
            if passes != (status == "qualified"):
                raise ValueError("pixel-window decision differs from the frozen screen")
            if passes:
                qualified.append(scene)
        windows.append({"scene_id": scene, "status": status, "center_scl": center, "water_pixels": water})
    if sorted(qualified) != sorted(x["scene_id"] for x in row["quality_screened_scenes"]):
        raise ValueError("qualified scene IDs differ from the manifest")
    return {
        "record_id": row["record_id"],
        "site_id": row["site_id"],
        "visit_date": row["visit_group_id"],
        "archived_catalogue_scene_count": len(features),
        "station_candidates": windows,
        "disposition": _attribute(len(features), len(candidates), centers, qualified),
    }


def audit(manifest_path: Path, catalogue_path: Path, pixels_path: Path) -> dict:
    manifest, manifest_sha = _read(manifest_path)
    catalogue, catalogue_sha = _read(catalogue_path)
    pixels, pixels_sha = _read(pixels_path)
    bound = manifest["forward_scope"]["inputs_sha256"]
    if (
        manifest["manifest_version"] != 4 or bound["FORWARD_2026_STAC.json"] != catalogue_sha
        or bound["FORWARD_2026_SCL.json"] != pixels_sha
    ):
        raise ValueError("the v4 manifest must bind these exact catalogue and pixel receipts")
    rows = [r for r in manifest["records"] if r["proposed_split"] == "proposed_test"
            and r["visit_group_id"].startswith("2026-")]
    row_ids = {r["source_csv_row"] for r in rows}
    if len(row_ids) != len(rows) or {r["visit_group_id"] for r in rows} != catalogue.keys():
        raise ValueError("catalogue request dates and unique reserved visits must match")
    observations: dict[int, dict] = defaultdict(dict)
    for scene, receipt in sorted(pixels.items()):
        for window in receipt["observations"]:
            row_id = window["csv_row"]
            if row_id not in row_ids or scene in observations[row_id]:
                raise ValueError("outside-cohort or duplicate scene window")
            observations[row_id][scene] = window
    results = [_audit_row(row, catalogue, observations) for row in rows]
    return {
        "schema_version": 1,
        "study": "2026 reserve-station imagery coverage across archived Lake Erie visits",
        "source_sha256": {"manifest": manifest_sha, "catalogue": catalogue_sha, "scl": pixels_sha},
        "sentinel_scene_classification_reference": SCL_REFERENCE,
        "station_records": len(results),
        "visit_dates": len(catalogue),
        "disposition_counts": dict(Counter(r["disposition"] for r in results)),
        "station_scene_status_counts": dict(Counter(
            item["status"] for r in results for item in r["station_candidates"]
        )),
        "rows": results,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("manifest", "catalogue", "scl", "output"):
        parser.add_argument(f"--{name}", required=True, type=Path)
    args = parser.parse_args()
    report = audit(args.manifest, args.catalogue, args.scl)
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, indent=2, sort_keys=True, allow_nan=False)
        stream.write("\n")


if __name__ == "__main__":
    main()
