"""Build a site-level evidence manifest from a frozen public campaign snapshot."""

from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import datetime
import json
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import yaml

from hydroshield.evaluation.blumenau_surface_water import MEASUREMENTS, SOURCE_CRS, _city_sites, _utc
from hydroshield.pipelines.prepare_satellite_context import sha256_file, sha256_text, valid_scl_mask


ZONE = ZoneInfo("America/Sao_Paulo")
SOURCE_KEY = "blumenau_public_surface_water_campaign"
CATALOGS = ("sentinel2-page-01.json", "sentinel2-page-02.json", "sentinel1.json", "landsat.json", "asf.json")


def _verify_snapshot(snapshot: Path) -> tuple[dict, dict]:
    inventory = json.loads((snapshot / "inputs.json").read_bytes())
    required = {"scope.json", *CATALOGS}
    if not required <= set(inventory):
        raise ValueError("the snapshot is missing required catalogue or scope files")
    for name, digest in inventory.items():
        path = snapshot / name
        if path.parent != snapshot or path.resolve().parent != snapshot.resolve() or sha256_file(path) != digest:
            raise ValueError(f"snapshot hash or path mismatch: {name}")
    return inventory, json.loads((snapshot / "scope.json").read_bytes())


@contextmanager
def _checked_raster(snapshot: Path, inventory: dict, scope: dict, item: dict, asset: str, name: str):
    import rasterio

    if name not in inventory:
        raise ValueError(f"no inventoried {asset} raster for {item['id']}")
    with rasterio.open(snapshot / name) as raster:
        tags = raster.tags()
        if (
            raster.crs is None
            or tags.get("source_item") != item["id"]
            or tags.get("source_asset") != asset
            or tags.get("source_href_sha256") != sha256_text(item["assets"][asset]["href"])
            or json.loads(tags.get("requested_bbox", "null")) != scope["clip_bounds_wgs84"]
        ):
            raise ValueError(f"raster provenance differs from the inventoried scene: {name}")
        yield raster


def _catalogued_items(snapshot: Path, scope: dict) -> dict[str, list[dict]]:
    results = {}
    seen = set()
    start, end = map(_utc, scope["search_window_utc"])
    if start >= end:
        raise ValueError("catalogue search window must have increasing UTC endpoints")
    matched = []
    for name in CATALOGS:
        doc = json.loads((snapshot / name).read_bytes())
        if doc["type"] != "FeatureCollection":
            raise ValueError(f"not a catalogue feature collection: {name}")
        links = [link for link in (doc.get("links") or []) if link["rel"] == "next"]
        if name == CATALOGS[0]:
            next_link, = links
            if next_link["href"] != scope["request_uris"][CATALOGS[1]]:
                raise ValueError("the second Sentinel-2 page does not bind the first")
        elif links:
            raise ValueError(f"incomplete catalogue search in {name}")
        items = doc["features"]
        if doc.get("numberReturned", len(items)) != len(items):
            raise ValueError(f"invalid returned scene count in {name}")
        if name in CATALOGS[:2]:
            matched.append(doc["numberMatched"])
        for item in items:
            props = item["properties"]
            if name == "asf.json":
                identifier, acquired = props["fileID"], props["startTime"]
            else:
                identifier, acquired = item["id"], props["datetime"]
            if not start <= _utc(acquired) < end:
                raise ValueError(f"scene outside the frozen window: {identifier}")
            if identifier in seen:
                raise ValueError(f"duplicate catalogue identifier: {identifier}")
            seen.add(identifier)
        results[name] = items
    total = sum(len(results[name]) for name in CATALOGS[:2])
    if any(count != total for count in matched):
        raise ValueError("Sentinel-2 pagination did not reproduce the declared scene count")
    return results


def _satellite_evidence(snapshot: Path, inventory: dict, scope: dict, item: dict, sites: list[dict]) -> dict:
    from rasterio.transform import rowcol
    from rasterio.warp import transform

    scene = item["id"]
    scl_name = f"{scene}.scl.tif"
    rgb_name = f"{scene}.rgb.tif"
    with _checked_raster(snapshot, inventory, scope, item, "scl", scl_name) as raster:
        if raster.count != 1 or raster.res != (20, 20):
            raise ValueError(f"expected one native 20 m SCL band for {scene}")
        values = raster.read(1)
        if not np.isin(values, np.arange(12)).all():
            raise ValueError(f"unrecognized SCL class in {scene}")
        valid = valid_scl_mask(values)
        longitude, latitude = zip(*(site["coordinates_wgs84"] for site in sites), strict=True)
        xs, ys = transform("EPSG:4326", raster.crs, longitude, latitude)
        rows, columns = rowcol(raster.transform, xs, ys)
        if any(not (1 <= row < raster.height - 1 and 1 <= col < raster.width - 1)
               for row, col in zip(rows, columns, strict=True)):
            raise ValueError(f"the 3 by 3 site neighborhood lies outside {scene}")
        counts = [
            {
                "scl_center_class": int(values[row, col]),
                "center_pixel_usable": bool(valid[row, col]),
                "usable_pixels_in_3x3": int(valid[row - 1:row + 2, col - 1:col + 2].sum()),
            }
            for row, col in zip(rows, columns, strict=True)
        ]
    rgb = None
    if rgb_name in inventory:
        with _checked_raster(snapshot, inventory, scope, item, "visual", rgb_name) as raster:
            if raster.count != 3 or raster.res != (10, 10):
                raise ValueError(f"expected three native 10 m visual bands for {scene}")
        rgb = {"path": rgb_name, "sha256": inventory[rgb_name]}
    return {
        "scene_id": scene,
        "acquired_at_utc": _utc(item["properties"]["datetime"]).isoformat(),
        "scl": {"path": scl_name, "sha256": inventory[scl_name]},
        "rgb": rgb,
        "usable_clip_pixels": int(valid.sum()),
        "clip_pixels": int(valid.size),
        "site_coverage": counts,
    }


def build_manifest(data_root: Path, snapshot: Path, source_register: Path) -> dict:
    from rasterio.warp import transform

    inventory, scope = _verify_snapshot(snapshot)
    source = yaml.safe_load(source_register.read_bytes())["sources"][SOURCE_KEY]
    campaign_path = data_root / source["local_path"]
    if sha256_file(campaign_path) != source["sha256"]:
        raise ValueError("municipal source differs from the registered snapshot")
    campaign = json.loads(campaign_path.read_bytes())
    if campaign["data_referencia"] != source["campaign_reference"]:
        raise ValueError("municipal campaign differs from the registered period")
    at = _utc(campaign["data_coleta"])
    local_day = at.astimezone(ZONE).date()
    sites = _city_sites(campaign, at)
    if len(sites) != source["rows"]:
        raise ValueError("municipal station count differs from the register")
    x, y = zip(*(site["coordinates_source_crs"] for site in sites), strict=True)
    longitudes, latitudes = transform(SOURCE_CRS, "EPSG:4326", x, y)
    for site, longitude, latitude in zip(sites, longitudes, latitudes, strict=True):
        site["coordinates_wgs84"] = [longitude, latitude]

    catalogs = _catalogued_items(snapshot, scope)
    satellite = [
        _satellite_evidence(snapshot, inventory, scope, item, sites)
        for name in CATALOGS[:2] for item in catalogs[name]
    ]
    records = []
    for site in sites:
        values = site["measurements"]
        records.append({
            "site_id": f"blumenau:smas:ponto:{site['site_number']:02}",
            "site_name": site["site_id"],
            "coordinates_wgs84": site["coordinates_wgs84"],
            "campaign_group_id": f"blumenau:smas:campaign:{local_day}",
            "spatial_holdout_group_id": None,
            "field_measurements": values,
            "field_timestamp_resolution": "campaign_only",
            "laboratory_outcomes": [],
            "reference_labels": {},
            "imagery": [],
            "split": None,
        })
    same_day_count = 0
    for scene in satellite:
        on_campaign_day = datetime.fromisoformat(scene["acquired_at_utc"]).astimezone(ZONE).date() == local_day
        scene["same_local_day_as_campaign_marker"] = on_campaign_day
        coverage = scene.pop("site_coverage")
        for record, probe in zip(records, coverage, strict=True):
            record["imagery"].append({"scene_id": scene["scene_id"], **probe})
            same_day_count += on_campaign_day and probe["center_pixel_usable"]

    return {
        "manifest_version": 1,
        "study_id": scope["study_id"],
        "status": "HOLD_FOR_JOINED_EVALUATION",
        "scope": "local public surface-water evidence alignment",
        "registered_field_source": {
            "path": source["local_path"], "sha256": source["sha256"],
            "published_campaign_timestamp_utc": at.isoformat(),
        },
        "campaign_day": local_day.isoformat(),
        "inputs_sha256": sha256_file(snapshot / "inputs.json"),
        "source_register_sha256": sha256_file(source_register),
        "catalogue_scene_counts": {name: len(items) for name, items in catalogs.items()},
        "measurement_definitions": MEASUREMENTS,
        "imagery": satellite,
        "records": records,
        "same_day_usable_site_scene_pairs": same_day_count,
        "same_day_center_pixel_rule": "center pixel passes native 20 m Sentinel-2 SCL filter",
        "comparison": {
            "spatial_holdout_eligible_records": 0,
            "blocking_evidence": [
                "sample-level collection times and qualified laboratory reports",
                "reviewed task labels and spatial holdout groups",
                "release scope for municipal measurements",
            ],
            "metrics": dict.fromkeys(("classification", "segmentation", "anomaly", "rag")),
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hydroshield-data", type=Path, required=True)
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--source-register", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = build_manifest(args.hydroshield_data, args.snapshot, args.source_register)
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, sort_keys=True, indent=2, allow_nan=False)
        stream.write("\n")


if __name__ == "__main__":
    main()
