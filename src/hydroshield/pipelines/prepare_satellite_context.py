"""Prepare a bounded, receipt-producing public-satellite research sample.

Real scene clips and manifests belong in a controlled directory outside Git.
This module records access failures and missing evidence instead of substituting
synthetic values.  It is an integration pipeline, not an operational detector.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

import numpy as np
import requests
import yaml

from hydroshield.ndwi import mndwi, ndwi
from hydroshield.pipelines.imerg_pixels import collect_imerg_pixels
from hydroshield.satellite_context import water_fraction


INVALID_SCL_CLASSES = frozenset({0, 1, 3, 8, 9, 10, 11})


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1_048_576), b""):
            digest.update(block)
    return digest.hexdigest()


def sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def valid_scl_mask(scene_classification: np.ndarray) -> np.ndarray:
    """Keep finite Sentinel-2 pixels not marked invalid/cloud/shadow/snow."""

    values = np.asarray(scene_classification)
    finite = np.isfinite(values)
    invalid = np.isin(values, tuple(INVALID_SCL_CLASSES))
    return finite & ~invalid


def apply_scale_offset(
    values: np.ndarray, *, scale: float, offset: float
) -> np.ndarray:
    """Apply published STAC raster scale/offset while preserving missingness."""

    source = np.asarray(values, dtype=np.float32)
    result = np.full(source.shape, np.nan, dtype=np.float32)
    valid = np.isfinite(source)
    result[valid] = source[valid] * float(scale) + float(offset)
    return result


def _request_json(
    method: str,
    url: str,
    *,
    json_body: Mapping[str, Any] | None = None,
    params: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    response = requests.request(
        method, url, json=json_body, params=params, timeout=60
    )
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict):
        raise ValueError(f"expected JSON object from {url}")
    return payload


def _search_stac(
    endpoint: str,
    *,
    collection: str,
    bbox: list[float],
    start: str,
    end: str,
    sort_cloud: bool = False,
) -> list[dict[str, Any]]:
    body: dict[str, Any] = {
        "collections": [collection],
        "bbox": bbox,
        "datetime": f"{start}/{end}",
        "limit": 20,
    }
    if sort_cloud:
        body["sortby"] = [{"field": "properties.eo:cloud_cover", "direction": "asc"}]
    payload = _request_json("POST", endpoint, json_body=body)
    features = payload.get("features", [])
    if not isinstance(features, list):
        raise ValueError("STAC response has no feature list")
    return [item for item in features if isinstance(item, dict)]


def _asset_scale_offset(asset: Mapping[str, Any]) -> tuple[float, float]:
    bands = asset.get("raster:bands", [])
    first = bands[0] if isinstance(bands, list) and bands else {}
    return float(first.get("scale", 1.0)), float(first.get("offset", 0.0))


def _read_window(
    href: str,
    bbox_wgs84: list[float],
) -> tuple[np.ndarray, Any, Any]:
    try:
        import rasterio
        from rasterio.warp import transform_bounds
        from rasterio.windows import from_bounds
    except ImportError as exc:
        raise RuntimeError(
            "Satellite integration requires the project geo extra: uv sync --extra geo"
        ) from exc

    with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR"):
        with rasterio.open(href) as source:
            projected = transform_bounds("EPSG:4326", source.crs, *bbox_wgs84)
            window = from_bounds(*projected, transform=source.transform)
            window = window.round_offsets().round_lengths()
            values = source.read(1, window=window, masked=True)
            array = np.ma.asarray(values, dtype=np.float32).filled(np.nan)
            return array, source.window_transform(window), source.crs


def _reproject_to_grid(
    values: np.ndarray,
    source_transform: Any,
    source_crs: Any,
    *,
    destination_shape: tuple[int, int],
    destination_transform: Any,
    destination_crs: Any,
    nearest: bool,
) -> np.ndarray:
    from rasterio.warp import Resampling, reproject

    output = np.full(destination_shape, np.nan, dtype=np.float32)
    reproject(
        source=values,
        destination=output,
        src_transform=source_transform,
        src_crs=source_crs,
        src_nodata=np.nan,
        dst_transform=destination_transform,
        dst_crs=destination_crs,
        dst_nodata=np.nan,
        resampling=Resampling.nearest if nearest else Resampling.bilinear,
    )
    return output


def _write_geotiff(
    path: Path,
    values: np.ndarray,
    *,
    transform: Any,
    crs: Any,
) -> None:
    import rasterio

    path.parent.mkdir(parents=True, exist_ok=True)
    with rasterio.open(
        path,
        "w",
        driver="GTiff",
        height=values.shape[0],
        width=values.shape[1],
        count=1,
        dtype="float32",
        crs=crs,
        transform=transform,
        nodata=np.nan,
        compress="deflate",
    ) as destination:
        destination.write(np.asarray(values, dtype=np.float32), 1)


def _summarize(values: np.ndarray) -> dict[str, Any]:
    array = np.asarray(values, dtype=np.float64)
    finite = array[np.isfinite(array)]
    if finite.size == 0:
        return {"pixel_count": int(array.size), "valid_pixels": 0}
    return {
        "pixel_count": int(array.size),
        "valid_pixels": int(finite.size),
        "valid_fraction": float(finite.size / array.size),
        "min": float(np.min(finite)),
        "p05": float(np.quantile(finite, 0.05)),
        "median": float(np.median(finite)),
        "p95": float(np.quantile(finite, 0.95)),
        "max": float(np.max(finite)),
    }


def _artifact(path: Path, controlled_root: Path) -> dict[str, Any]:
    return {
        "path": str(path.relative_to(controlled_root)),
        "bytes": path.stat().st_size,
        "sha256": sha256_file(path),
    }


def _public_item(item: Mapping[str, Any], asset_keys: list[str]) -> dict[str, Any]:
    assets = item.get("assets", {})
    return {
        "item_id": item.get("id"),
        "collection": item.get("collection"),
        "datetime": item.get("properties", {}).get("datetime"),
        "asset_href_hashes": {
            key: sha256_text(str(assets[key]["href"])) for key in asset_keys
        },
    }


def add_imerg_pixels(
    run_root: Path,
    manifest: dict[str, Any],
    receipt: dict[str, Any],
    *,
    imerg_evidence: Path | None = None,
) -> None:
    config = manifest["configuration"]
    gpm = config["gpm_imerg"]
    if "image_service" not in gpm:
        return
    source = manifest["sources"]["gpm_imerg"]
    report = receipt["cleaning"]["gpm_imerg"]
    evidence_path = run_root / "raw" / "gpm_imerg_native_cell_samples.json"
    try:
        replay_bytes = imerg_evidence.read_bytes() if imerg_evidence is not None else None
        recorded = json.loads(replay_bytes) if replay_bytes is not None else None
        if imerg_evidence is not None and not isinstance(recorded, dict):
            raise ValueError("Recorded IMERG evidence must be a JSON object")
        summary = collect_imerg_pixels(
            gpm, config["aoi"]["bbox_wgs84"], source["granules"], evidence_path,
            lambda url, params: _request_json("GET", url, params=params),
            recorded=recorded,
        )
    except requests.RequestException as exc:
        report["pixel_access"] = "IMAGE_SERVICE_REQUEST_FAILED"
        report["pixel_error"] = type(exc).__name__
        return
    except (KeyError, TypeError, ValueError) as exc:
        report["pixel_access"] = "IMAGE_SERVICE_EVIDENCE_INVALID"
        report["pixel_error"] = str(exc)
        return

    descriptor = _artifact(evidence_path, run_root)
    manifest["artifacts"].append(descriptor)
    source["pixel_evidence"] = descriptor
    if replay_bytes is not None:
        source["recorded_response_sha256"] = hashlib.sha256(replay_bytes).hexdigest()
    report["pixel_access"] = "NATIVE_CELL_FULL_WINDOW_VERIFIED"
    report["pixel_input_mode"] = "recorded_responses" if replay_bytes is not None else "live_service"
    report["accumulation_result"] = summary
    receipt["status"] = "REAL_SENTINEL_AND_GPM_PIXELS_PROCESSED"
    receipt["decision"]["pipeline_proof"] = "PASS_FOR_BOUNDED_PUBLIC_SENTINEL_AND_IMERG_SAMPLE"
    rainfall = receipt["equation_trace"][-1]
    rainfall["real_input"] = "CMR-bound NASA Earthdata ImageServer samples at one native IMERG cell"
    rainfall["decision_rule"] = "require a finite rate and matching raster and time for every half-hour"
    rainfall["measured_output"] = summary


def prepare(
    config_path: Path, controlled_root: Path, *, imerg_evidence: Path | None = None,
) -> dict[str, Any]:
    """Fetch real public pixels and write a revision-bound cleaning receipt."""

    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    bbox = [float(value) for value in config["aoi"]["bbox_wgs84"]]
    start = str(config["aoi"]["observation_window_utc"]["start"])
    end = str(config["aoi"]["observation_window_utc"]["end"])
    run_root = controlled_root / config["aoi"]["aoi_id"]
    raw_root = run_root / "raw"
    processed_root = run_root / "processed"
    receipt_root = run_root / "receipts"
    for directory in (raw_root, processed_root, receipt_root):
        directory.mkdir(parents=True, exist_ok=True)

    s2_config = config["sentinel_2"]
    s2_items = _search_stac(
        s2_config["stac_endpoint"],
        collection=s2_config["collection"],
        bbox=bbox,
        start=start,
        end=end,
        sort_cloud=True,
    )
    if not s2_items:
        raise RuntimeError("no Sentinel-2 item intersects the frozen AOI/window")
    s2_item = s2_items[0]
    s2_assets = s2_item["assets"]

    green_raw, grid_transform, grid_crs = _read_window(s2_assets["green"]["href"], bbox)
    nir_raw, nir_transform, nir_crs = _read_window(s2_assets["nir"]["href"], bbox)
    swir_raw, swir_transform, swir_crs = _read_window(s2_assets["swir16"]["href"], bbox)
    scl_raw, scl_transform, scl_crs = _read_window(s2_assets["scl"]["href"], bbox)

    if nir_raw.shape != green_raw.shape or nir_transform != grid_transform:
        nir_raw = _reproject_to_grid(
            nir_raw,
            nir_transform,
            nir_crs,
            destination_shape=green_raw.shape,
            destination_transform=grid_transform,
            destination_crs=grid_crs,
            nearest=False,
        )
    swir_raw = _reproject_to_grid(
        swir_raw,
        swir_transform,
        swir_crs,
        destination_shape=green_raw.shape,
        destination_transform=grid_transform,
        destination_crs=grid_crs,
        nearest=False,
    )
    scl_aligned = _reproject_to_grid(
        scl_raw,
        scl_transform,
        scl_crs,
        destination_shape=green_raw.shape,
        destination_transform=grid_transform,
        destination_crs=grid_crs,
        nearest=True,
    )

    green = apply_scale_offset(
        green_raw, scale=_asset_scale_offset(s2_assets["green"])[0], offset=_asset_scale_offset(s2_assets["green"])[1]
    )
    nir_values = apply_scale_offset(
        nir_raw, scale=_asset_scale_offset(s2_assets["nir"])[0], offset=_asset_scale_offset(s2_assets["nir"])[1]
    )
    swir = apply_scale_offset(
        swir_raw, scale=_asset_scale_offset(s2_assets["swir16"])[0], offset=_asset_scale_offset(s2_assets["swir16"])[1]
    )
    quality = valid_scl_mask(scl_aligned)
    ndwi_values = ndwi(green, nir_values)
    mndwi_values = mndwi(green, swir)
    ndwi_threshold = float(config["research_only_thresholds"]["ndwi"])
    mndwi_threshold = float(config["research_only_thresholds"]["mndwi"])
    ndwi_fraction = water_fraction(ndwi_values, quality, threshold=ndwi_threshold)
    mndwi_fraction = water_fraction(mndwi_values, quality, threshold=mndwi_threshold)

    artifacts: list[Path] = []
    for name, values, folder in (
        ("s2_green_reflectance.tif", green, raw_root),
        ("s2_nir_reflectance.tif", nir_values, raw_root),
        ("s2_swir16_reflectance.tif", swir, raw_root),
        ("s2_scl_aligned.tif", scl_aligned, raw_root),
        ("s2_ndwi.tif", ndwi_values, processed_root),
        ("s2_mndwi.tif", mndwi_values, processed_root),
    ):
        path = folder / name
        _write_geotiff(path, values, transform=grid_transform, crs=grid_crs)
        artifacts.append(path)

    s1_config = config["sentinel_1"]
    s1_items = _search_stac(
        s1_config["stac_endpoint"],
        collection=s1_config["collection"],
        bbox=bbox,
        start=start,
        end=end,
    )
    if not s1_items:
        raise RuntimeError("no Sentinel-1 RTC item intersects the frozen AOI/window")
    s1_item = s1_items[0]
    s1_values: dict[str, np.ndarray] = {}
    for key in ("vv", "vh"):
        original_href = s1_item["assets"][key]["href"]
        signed = _request_json(
            "GET", s1_config["sign_endpoint"], params={"href": original_href}
        )["href"]
        values, transform, crs = _read_window(str(signed), bbox)
        aligned = _reproject_to_grid(
            values,
            transform,
            crs,
            destination_shape=green_raw.shape,
            destination_transform=grid_transform,
            destination_crs=grid_crs,
            nearest=False,
        )
        s1_values[key] = aligned
        path = raw_root / f"s1_{key}_rtc_gamma0.tif"
        _write_geotiff(path, aligned, transform=grid_transform, crs=grid_crs)
        artifacts.append(path)

    gpm_config = config["gpm_imerg"]
    gpm_params = {
        "short_name": gpm_config["short_name"],
        "version": str(gpm_config["version"]),
        "temporal": f'{gpm_config["metadata_window_utc"]["start"]},{gpm_config["metadata_window_utc"]["end"]}',
        "bounding_box": ",".join(str(value) for value in bbox),
        "page_size": int(gpm_config["expected_intervals"]),
        "sort_key": "start_date",
    }
    gpm_payload = _request_json("GET", gpm_config["cmr_endpoint"], params=gpm_params)
    gpm_entries = gpm_payload.get("feed", {}).get("entry", [])
    gpm_metadata = [
        {
            "granule_id": entry.get("id"),
            "time_start": entry.get("time_start"),
            "time_end": entry.get("time_end"),
            "data_href_hashes": [
                sha256_text(str(link.get("href")))
                for link in entry.get("links", [])
                if "data#" in str(link.get("rel", "")) or "s3#" in str(link.get("rel", ""))
            ],
        }
        for entry in gpm_entries
    ]

    manifest = {
        "schema_version": "1.0",
        "created_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "configuration": config,
        "configuration_sha256": sha256_file(config_path),
        "sources": {
            "sentinel_2": _public_item(s2_item, ["green", "nir", "swir16", "scl"]),
            "sentinel_1": _public_item(s1_item, ["vv", "vh"]),
            "gpm_imerg": {
                "collection": f'{gpm_config["short_name"]}.{gpm_config["version"]}',
                "granules": gpm_metadata,
            },
        },
        "artifacts": [_artifact(path, run_root) for path in artifacts],
    }
    manifest_path = receipt_root / "satellite_source_manifest.json"

    receipt = {
        "schema_version": "1.0",
        "receipt_type": "public_satellite_cleaning_and_equation_trace",
        "status": "REAL_SENTINEL_PIXELS_PROCESSED_GPM_METADATA_ONLY",
        "aoi_id": config["aoi"]["aoi_id"],
        "basin_id": config["aoi"]["basin_id"],
        "jurisdiction": config["aoi"]["jurisdiction"],
        "observation_window_utc": config["aoi"]["observation_window_utc"],
        "cleaning": {
            "sentinel_2": {
                "source_item": s2_item["id"],
                "pixels_before_quality_filter": int(green.size),
                "pixels_after_quality_filter": int(quality.sum()),
                "excluded_pixels": int(green.size - quality.sum()),
                "valid_fraction": float(quality.mean()),
                "steps": [
                    "clip remote COG assets to frozen WGS84 AOI",
                    "apply STAC raster scale and offset",
                    "reproject SWIR and SCL to the 10 m green/NIR grid",
                    "exclude SCL no-data, defective, shadow, cloud, cirrus and snow classes",
                    "retain invalid values as NaN; no imputation",
                ],
            },
            "sentinel_1": {
                "source_item": s1_item["id"],
                "steps": [
                    "clip signed public RTC COG assets to frozen WGS84 AOI",
                    "align VV/VH gamma-naught arrays to the Sentinel-2 analysis grid",
                    "retain invalid values as NaN; no water threshold applied",
                ],
                "vv_summary": _summarize(s1_values["vv"]),
                "vh_summary": _summarize(s1_values["vh"]),
            },
            "gpm_imerg": {
                "granules_found": len(gpm_entries),
                "expected_intervals": int(gpm_config["expected_intervals"]),
                "metadata_coverage": len(gpm_entries) / int(gpm_config["expected_intervals"]),
                "pixel_access": "IMAGE_SERVICE_NOT_CONFIGURED",
                "accumulation_result": None,
            },
        },
        "equation_trace": [
            {
                "equation": "NDWI=(G-NIR)/(G+NIR)",
                "implementation": "hydroshield.ndwi.ndwi",
                "test": "tests/test_ndwi.py and tests/test_satellite_context.py",
                "real_input": f'{s2_item["id"]}:green,nir,scl',
                "decision_rule": f"quality-approved NDWI > {ndwi_threshold}; exploratory only",
                "measured_output": {
                    "water_fraction": ndwi_fraction.fraction,
                    "water_pixels": ndwi_fraction.water_pixels,
                    "valid_pixels": ndwi_fraction.valid_pixels,
                    "expected_pixels": ndwi_fraction.expected_pixels,
                },
            },
            {
                "equation": "MNDWI=(G-SWIR)/(G+SWIR)",
                "implementation": "hydroshield.ndwi.mndwi",
                "test": "tests/test_ndwi.py and tests/test_satellite_context.py",
                "real_input": f'{s2_item["id"]}:green,swir16,scl',
                "decision_rule": f"quality-approved MNDWI > {mndwi_threshold}; exploratory only",
                "measured_output": {
                    "water_fraction": mndwi_fraction.fraction,
                    "water_pixels": mndwi_fraction.water_pixels,
                    "valid_pixels": mndwi_fraction.valid_pixels,
                    "expected_pixels": mndwi_fraction.expected_pixels,
                },
            },
            {
                "equation": "P=sum(rate_t*duration_t)",
                "implementation": "hydroshield.satellite_context.precipitation_accumulation",
                "test": "tests/test_satellite_context.py",
                "real_input": f"{len(gpm_entries)} pinned CMR granule records; pixel values unavailable",
                "decision_rule": "none; fail closed until authorized pixel retrieval and coverage audit",
                "measured_output": None,
            },
        ],
        "decision": {
            "pipeline_proof": "PASS_FOR_BOUNDED_PUBLIC_SENTINEL_SAMPLE",
            "satellite_performance_claim": "BLOCKED",
            "operator_value_claim": "BLOCKED",
            "contamination_or_potability_claim": "PROHIBITED",
        },
        "claim_ceiling": config["claim_ceiling"],
    }
    add_imerg_pixels(run_root, manifest, receipt, imerg_evidence=imerg_evidence)
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    receipt["manifest_sha256"] = sha256_file(manifest_path)
    receipt_path = receipt_root / "satellite_cleaning_receipt.json"
    receipt_path.write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return {"run_root": str(run_root), "receipt": receipt, "receipt_path": str(receipt_path)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--controlled-root", type=Path, required=True)
    parser.add_argument("--imerg-evidence", type=Path)
    arguments = parser.parse_args()
    result = prepare(
        arguments.config.resolve(), arguments.controlled_root.resolve(),
        imerg_evidence=arguments.imerg_evidence,
    )
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
