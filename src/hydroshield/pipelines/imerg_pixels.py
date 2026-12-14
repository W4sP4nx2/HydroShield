"""Collect Final Run IMERG rainfall at one native grid cell for a bounded AOI."""

from __future__ import annotations

import json
import math
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Callable, Mapping

import numpy as np

from hydroshield.satellite_context import precipitation_accumulation

FINAL_IMAGE_SERVICE = (
    "https://gis.earthdata.nasa.gov/portal/rest/services/GESDISC/GPM_3IMERGHH/ImageServer"
)
DOI = "10.5067/GPM/IMERG/3B-HH/07"
INTERVAL = timedelta(minutes=30)
GRID_DEGREES = 0.1
BATCH_SIZE = 12


def _date(value: str) -> datetime:
    dt = datetime.fromisoformat(value)
    if dt.utcoffset() != timedelta(0):
        raise ValueError("IMERG timestamps must be in UTC")
    return dt


def _millis(dt: datetime) -> int:
    return int(dt.timestamp() * 1000)


def _single_cell(bbox: list[float]) -> tuple[list[float], tuple[float, float]]:
    min_x, min_y, max_x, max_y = bbox
    if not (-180 <= min_x < max_x <= 180 and -90 <= min_y < max_y <= 90):
        raise ValueError("IMERG requires a valid WGS84 bounding box")
    west = math.floor(((min_x + max_x) / 2) * 10) / 10
    south = math.floor(((min_y + max_y) / 2) * 10) / 10
    east, north = round(west + GRID_DEGREES, 4), round(south + GRID_DEGREES, 4)
    if min_x < west or min_y < south or max_x > east or max_y > north:
        raise ValueError("This IMERG research sample requires an AOI inside one native cell")
    return [west, south, east, north], (round((west + east) / 2, 4), round((south + north) / 2, 4))


def _time_index(
    config: Mapping[str, Any], granules: list[dict[str, Any]]
) -> tuple[dict[int, str], int, int]:
    window = config["metadata_window_utc"]
    start, end = _date(window["start"]), _date(window["end"])
    count = config["expected_intervals"]
    if (
        type(count) is not int or not 0 < count <= 48
        or end - start != count * INTERVAL
        or (start.minute % 30 or start.second or start.microsecond)
    ):
        raise ValueError("IMERG requires up to 48 exact half-hour intervals")
    expected = {_millis(start + i * INTERVAL) for i in range(count)}
    mapping = {}
    for row in granules:
        granule = row.get("granule_id")
        first, last = _date(row["time_start"]), _date(row["time_end"])
        time = _millis(first)
        if (
            not isinstance(granule, str) or not granule or time in mapping
            or last != first + INTERVAL - timedelta(milliseconds=1)
        ):
            raise ValueError("IMERG CMR granule identity or duration is invalid")
        mapping[time] = granule
    if set(mapping) != expected or len(set(mapping.values())) != count:
        raise ValueError("IMERG CMR granules do not match every configured half-hour")
    return mapping, _millis(start), _millis(end)


def _catalog_index(payload: dict[str, Any], times: dict[int, str]) -> dict[int, dict[str, Any]]:
    catalog = {}
    seen_times = set()
    for feature in payload.get("features", []):
        row = feature["attributes"]
        raster_id, time = row["objectid"], row["stdtime"]
        if (
            row["variable"] != "precipitation" or time not in times or time in seen_times
            or type(raster_id) is not int or raster_id < 1 or raster_id in catalog
        ):
            raise ValueError("IMERG image catalog contains an unexpected variable, raster or time")
        catalog[raster_id] = row
        seen_times.add(time)
    if seen_times != times.keys() or payload.get("exceededTransferLimit"):
        raise ValueError("IMERG image catalog is missing half-hour slices")
    return catalog


def _read_samples(
    payload: dict[str, Any],
    catalog: dict[int, dict[str, Any]],
    ids: list[int],
    point: tuple[float, float],
) -> dict[int, float]:
    samples: dict[int, float] = {}
    allowed = set(ids)
    for sample in payload.get("samples", []):
        key = sample["rasterId"]
        if key not in allowed or key in samples:
            raise ValueError("IMERG reply contains a duplicate or unlocked raster")
        row = sample["attributes"]
        catalog_row = catalog[key]
        location = sample["location"]
        value = float(sample["value"])
        if (
            any(row.get(field) != catalog_row[field] for field in ("objectid", "name", "variable", "stdtime"))
            or location.get("spatialReference", {}).get("wkid") != 4326
            or not math.isclose(float(location["x"]), point[0], abs_tol=1e-7)
            or not math.isclose(float(location["y"]), point[1], abs_tol=1e-7)
            or not math.isclose(float(sample["resolution"]), GRID_DEGREES, abs_tol=1e-7)
            or not math.isfinite(value) or value < 0
        ):
            raise ValueError("IMERG numeric sample does not match its native cell and time")
        samples[key] = value
    if samples.keys() != allowed:
        raise ValueError("IMERG native cell is missing raster samples")
    return samples


def collect_imerg_pixels(
    config: Mapping[str, Any],
    bbox: list[float],
    granules: list[dict[str, Any]],
    output: Path,
    get_json: Callable[[str, dict[str, Any]], dict[str, Any]],
    *,
    recorded: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Require one valid numeric sample per catalogued half-hour, then integrate."""
    service = config["image_service"]
    if service != FINAL_IMAGE_SERVICE or (config["short_name"], str(config["version"])) != ("GPM_3IMERGHH", "07"):
        raise ValueError("IMERG service must match the Final Run V07 catalog")
    bounds, point = _single_cell(bbox)
    times, start, end = _time_index(config, granules)
    if recorded is None:
        catalog_response = get_json(f"{service}/query", {
            "f": "json", "where": "1=1", "time": f"{start},{end - 1}",
            "outFields": "objectid,name,variable,stdtime", "returnGeometry": "false",
            "resultRecordCount": len(times),
        })
    else:
        if (
            recorded.get("schema_version") != 1 or recorded.get("image_service") != service
            or recorded.get("cmr_granule_ids_by_epoch_ms") != {str(key): val for key, val in times.items()}
        ):
            raise ValueError("Recorded IMERG data does not match this CMR observation window")
        catalog_response = recorded["image_catalog"]
    catalog = _catalog_index(catalog_response, times)
    ids = sorted(catalog, key=lambda i: catalog[i]["stdtime"])
    groups = [ids[i:i + BATCH_SIZE] for i in range(0, len(ids), BATCH_SIZE)]

    def fetch(group: list[int]) -> dict[str, Any]:
        return get_json(f"{service}/getSamples", {
            "f": "json", "geometryType": "esriGeometryPoint",
            "geometry": json.dumps({"x": point[0], "y": point[1], "spatialReference": {"wkid": 4326}}),
            "outFields": "objectid,name,variable,stdtime",
            "interpolation": "RSP_NearestNeighbor", "returnFirstValueOnly": "false",
            "mosaicRule": json.dumps({"mosaicMethod": "esriMosaicLockRaster", "lockRasterIds": group}),
        })

    if recorded is None:
        with ThreadPoolExecutor(max_workers=2) as executor:
            responses = list(executor.map(fetch, groups))
    else:
        responses = recorded["sample_responses"]
    values: dict[int, float] = {}
    for group, payload in zip(groups, responses, strict=True):
        values.update(_read_samples(payload, catalog, group, point))
    rates = np.asarray([values[key] for key in ids])
    metric = precipitation_accumulation(rates, np.full(len(ids), 0.5))
    summary = {
        "source_doi": DOI,
        "cell_bounds_wgs84": bounds,
        "sample_point_wgs84": list(point),
        "native_grid_degrees": GRID_DEGREES,
        "window_utc": dict(config["metadata_window_utc"]),
        "rate_unit": "mm/h",
        "accumulation_mm": metric.value,
        "expected_intervals": metric.expected_count,
        "valid_intervals": metric.valid_count,
    }
    output.write_text(json.dumps({
        "schema_version": 1,
        "image_service": service,
        "summary": summary,
        "cmr_granule_ids_by_epoch_ms": times,
        "image_catalog": catalog_response,
        "sample_responses": responses,
    }, indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8")
    return summary
