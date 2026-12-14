"""Replay the source clocks and coverage for the registered Blumenau flood day."""

from __future__ import annotations

import argparse
from datetime import UTC, date, datetime, time, timedelta
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from hydroshield.pipelines.imerg_pixels import FINAL_IMAGE_SERVICE, collect_imerg_pixels
from hydroshield.pipelines.prepare_satellite_context import valid_scl_mask


LANDSAT_EXCLUDED_QA_BITS = 0b111111
INPUT_FILES = (
    "scope.json", "blumenau-flood-register.html", "cems-rapid.json", "s1-rtc-broad.json",
    "asf-october-broad.json", "s2.json", "landsat.json", "landsat-mpc-oct14.json",
    "october-cmr-granules.json", "october-imerg-native-cell.json",
    "october11_s2_scl.tif", "october14_landsat9_qa_pixel.tif",
)


def local_day_bounds(day: date, zone: str) -> tuple[datetime, datetime]:
    local = ZoneInfo(zone)
    start = datetime.combine(day, time.min, local)
    end = datetime.combine(day + timedelta(days=1), time.min, local)
    return start.astimezone(UTC), end.astimezone(UTC)


def municipal_stage(html: str, day: date) -> float:
    tables = pd.read_html(StringIO(html), decimal=",", thousands=None)
    stages, = (table for table in tables if set(table.columns) == {"Ano", "Data", "Cota"})
    match = stages.loc[
        stages["Ano"].astype(str).str.strip().eq(str(day.year))
        & stages["Data"].astype(str).str.strip().eq(day.strftime("%d/%m")), "Cota"
    ]
    if len(match) != 1 or not np.isfinite(float(match.iloc[0])):
        raise ValueError("expected one finite registered stage for the selected local day")
    return float(match.iloc[0])


def landsat_qa_mask(values: np.ndarray) -> np.ndarray:
    finite = np.isfinite(values)
    invalid = finite & ((values < 0) | (values > 65_535) | (values != np.floor(values)))
    if invalid.any():
        raise ValueError("Landsat QA_PIXEL must contain unsigned integer flags")
    bits = np.where(finite, values, 1).astype(np.uint16)
    return finite & ((bits & LANDSAT_EXCLUDED_QA_BITS) == 0)


def optical_quality(
    data: bytes, sensor: str, *, item_id: str, href: str, bbox: list[float],
) -> dict:
    from rasterio.io import MemoryFile

    with MemoryFile(data) as memory, memory.open() as source:
        values = source.read(1, masked=True).astype(np.float32).filled(np.nan)
        if source.crs is None or source.count != 1:
            raise ValueError("optical quality clip must have one band and an explicit CRS")
        tags = source.tags()
        asset = "scl" if sensor == "sentinel_2" else "qa_pixel"
        if (
            tags.get("source_item") != item_id or tags.get("source_asset") != asset
            or tags.get("source_href_sha256") != sha256(href.encode()).hexdigest()
            or json.loads(tags["requested_bbox"]) != bbox
        ):
            raise ValueError("optical quality clip does not bind the selected item, asset and research window")
        valid = valid_scl_mask(values) if sensor == "sentinel_2" else landsat_qa_mask(values)
        return {
            "quality_approved_pixels": int(valid.sum()), "window_pixels": values.size,
            "quality_approved_fraction": float(valid.mean()),
            "crs": source.crs.to_string(), "pixel_size_m": list(source.res),
        }


def scene_summary(payload: dict, start: datetime, end: datetime, *, asf: bool = False) -> dict:
    items = []
    for feature in payload["features"]:
        props = feature["properties"]
        name = props["fileID"] if asf else feature["id"]
        at = datetime.fromisoformat(props["startTime"] if asf else props["datetime"])
        if at.utcoffset() != timedelta(0):
            raise ValueError("satellite catalogue timestamps must be in UTC")
        items.append({"item_id": name, "acquired_utc": at.isoformat(), "on_local_flood_day": start <= at < end})
    return {
        "catalogued_records": len(items),
        "records_on_local_flood_day": sum(item["on_local_flood_day"] for item in items),
        "items": sorted(items, key=lambda item: (item["acquired_utc"], item["item_id"])),
    }


def cems_october_references(payload: dict, year: int) -> dict:
    rows = payload["results"]
    october = f"{year:04d}-10-"
    if (payload["next"] is not None or payload["count"] != len(rows)
            or not min(item["activationTime"] for item in rows) < october
            or not max(item["activationTime"] for item in rows) > f"{year:04d}-11-"):
        raise ValueError("the CEMS snapshot must cover the entire October window")
    month = [item for item in rows if item["activationTime"].startswith(october)]
    return {
        "catalogue_records": len(rows), "activations_in_october": len(month),
        "brazil_activations_in_october": [item["code"] for item in month
                                         if {"brazil", "brasil"} & {name.casefold() for name in item["countries"]}],
        "evidence_scope": "public Rapid Mapping listing snapshot",
    }


def replay(root: Path) -> dict:
    manifest_bytes = (root / "inputs.json").read_bytes()
    inventory = json.loads(manifest_bytes)
    if set(inventory) != set(INPUT_FILES):
        raise ValueError("event inventory must bind exactly the configured inputs")
    files = {}
    for name in INPUT_FILES:
        payload = (root / name).read_bytes()
        if sha256(payload).hexdigest() != inventory[name]:
            raise ValueError(f"archived evidence digest differs: {name}")
        files[name] = payload

    spec = json.loads(files["scope.json"])
    day = date.fromisoformat(spec["local_day"])
    start, end = local_day_bounds(day, spec["local_timezone"])
    stage_m = municipal_stage(files["blumenau-flood-register.html"].decode(), day)
    if stage_m != spec["reference_stage_m"]:
        raise ValueError("municipal stage differs from the registered historical observation")
    gpm_config = {
        "short_name": "GPM_3IMERGHH", "version": "07", "image_service": FINAL_IMAGE_SERVICE,
        "metadata_window_utc": {"start": start.isoformat(), "end": end.isoformat()},
        "expected_intervals": 48,
    }
    # The original acquisition uses Z notation. Retain it with the replayed receipt.
    gpm_config["metadata_window_utc"] = {
        name: stamp.replace("+00:00", "Z") for name, stamp in gpm_config["metadata_window_utc"].items()
    }

    def unexpected_fetch(*_):
        raise AssertionError("historical evidence replay must be offline")

    with TemporaryDirectory(prefix="hydroshield-blumenau-imerg-") as temp:
        rainfall = collect_imerg_pixels(
            gpm_config, spec["bounds_wgs84"], json.loads(files["october-cmr-granules.json"]),
            Path(temp) / "imerg.json", unexpected_fetch,
            recorded=json.loads(files["october-imerg-native-cell.json"]),
        )
    scenes = {
        "sentinel_1_rtc": scene_summary(json.loads(files["s1-rtc-broad.json"]), start, end),
        "sentinel_1_asf": scene_summary(json.loads(files["asf-october-broad.json"]), start, end, asf=True),
        "sentinel_2": scene_summary(json.loads(files["s2.json"]), start, end),
        "landsat": scene_summary(json.loads(files["landsat.json"]), start, end),
    }
    probes = {}
    for sensor, raster, stac, asset in (
        ("sentinel_2", "october11_s2_scl.tif", "s2.json", "scl"),
        ("landsat_9", "october14_landsat9_qa_pixel.tif", "landsat-mpc-oct14.json", "qa_pixel"),
    ):
        item_id = spec["optical_quality_probes"][sensor]
        item, = [row for row in json.loads(files[stac])["features"] if row["id"] == item_id]
        selected = scene_summary({"features": [item]}, start, end)["items"][0]
        quality = optical_quality(
            files[raster], sensor, item_id=item_id, href=item["assets"][asset]["href"], bbox=spec["bounds_wgs84"],
        )
        probes[sensor] = {**selected, **quality}
    blockers = ["INDEPENDENT_EVENT_EXTENT_MISSING_FROM_EVIDENCE"]
    if not any(catalogue["records_on_local_flood_day"] for catalogue in scenes.values()):
        blockers.append("NO_SCENE_IN_REPLAYED_CATALOGUES_ON_REGISTERED_DAY")
    return {
        "schema_version": 1, "case_id": spec["case_id"],
        "scope": "flood-day context and image availability audit",
        "input_inventory_sha256": sha256(manifest_bytes).hexdigest(),
        "evaluator_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "bounds_wgs84": spec["bounds_wgs84"], "sources": spec["sources"],
        "local_registered_day": day.isoformat(), "local_timezone": spec["local_timezone"],
        "clock_interpretation": "the municipal record supplies a local date without a peak timestamp",
        "local_day_utc": [start.isoformat(), end.isoformat()],
        "municipal_stage_m": stage_m, "imerg": rainfall,
        "catalogue_search_utc": {"optical": spec["optical_search_utc"], "radar": spec["radar_search_utc"]},
        "scene_catalogues": scenes, "nearby_optical_quality": probes,
        "cems_reference_lookup": cems_october_references(json.loads(files["cems-rapid.json"]), day.year),
        "extent_validation_status": "HOLD", "extent_validation_blockers": blockers,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = replay(args.data_root)
    with args.output.open("x", encoding="utf-8") as output:
        output.write(json.dumps(result, indent=2, sort_keys=True, allow_nan=False) + "\n")
    print(f"Replayed historical event evidence to {args.output}")


if __name__ == "__main__":
    main()
