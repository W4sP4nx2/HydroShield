"""Evaluate fixed optical water indices against independent FloodPlanet masks."""

from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime
from importlib.metadata import version
import json
from pathlib import Path

import numpy as np
import rasterio
from rasterio.enums import Resampling
from rasterio.transform import Affine
from rasterio.warp import reproject

from hydroshield.evaluation.metrics import boundary_metrics, confusion_counts, metrics_from_counts
from hydroshield.ndwi import mndwi, ndwi, threshold_water
from hydroshield.pipelines.prepare_satellite_context import sha256_file


IGNORE = 255
METHODS = ("NDWI", "MNDWI")


def _json(path: Path) -> dict:
    return json.loads(path.read_bytes())


def _chip_metadata(path: Path, *, event: str, chip: str, day: str) -> dict:
    properties = _json(path)["properties"]
    if (properties["Event"], properties["Chip_ID"]) != (event, chip):
        raise ValueError(f"publisher chip identity differs: {path.name}")
    if datetime.fromisoformat(properties["datetime"]).date().isoformat() != day:
        raise ValueError(f"publisher metadata does not support the paired event date: {path.name}")
    return properties


def _label_fraction(label, target) -> tuple[np.ndarray, np.ndarray, dict]:
    raw = label.read(1)
    if label.count != 1 or label.crs is None or not np.isin(raw, (0, 1, 2)).all():
        raise ValueError(f"invalid FloodPlanet reference categories: {label.name}")
    counts = {str(code): int(np.count_nonzero(raw == code)) for code in (0, 1, 2)}
    # A zero-support border makes partial coverage at the label footprint visible.
    margin = 8
    transform = label.transform * Affine.translation(-margin, -margin)
    supports = []
    for feature in (raw != 0, raw == 2):
        projected = np.zeros(target.shape, dtype=np.float32)
        reproject(
            np.pad(feature, margin).astype("uint8"), projected,
            src_transform=transform, src_crs=label.crs, dst_transform=target.transform,
            dst_crs=target.crs, resampling=Resampling.average,
        )
        supports.append(projected)
    valid, water = supports
    fraction = np.divide(water, valid, where=valid > 0, out=np.zeros_like(valid))
    return valid, fraction, counts


def _tile(root: Path, assets: dict, event: str, chip: str, day: str, policy: dict, masks: Path | None) -> dict:
    image_stac = _chip_metadata(root / assets["image_stac"], event=event, chip=chip, day=day)
    label_stac = _chip_metadata(root / assets["label_stac"], event=event, chip=chip, day=day)
    bands = [band["description"].strip().casefold() for band in image_stac["eo:bands"]]
    band_ids = [bands.index(name) + 1 for name in ("green", "nir", "swir 1")]
    with rasterio.open(root / assets["image"]) as source, rasterio.open(root / assets["label"]) as labels:
        if source.crs is None or source.count != len(bands):
            raise ValueError(f"Sentinel-2 stack differs from the publisher catalogue: {chip}")
        samples = source.read(band_ids, masked=True).astype("float32").filled(np.nan)
        green, near_infrared, shortwave_infrared = samples
        support, water_fraction, native_labels = _label_fraction(labels, source)
        profile = source.profile
    indices = {"NDWI": ndwi(green, near_infrared), "MNDWI": mndwi(green, shortwave_infrared)}
    reference_valid = support >= policy["score_if_fully_labelled_fraction_at_least"]
    sensor_valid = (samples >= 0).all(axis=0) & np.isfinite(indices["NDWI"]) & np.isfinite(indices["MNDWI"])
    valid = reference_valid & sensor_valid
    coverage = float(valid.mean())
    row = {
        "event": event, "chip": chip, "date": day, "shape": list(valid.shape),
        "aligned_eligible_fraction": coverage, "publisher_label_counts": native_labels,
        "aligned_reference_fraction": float(reference_valid.mean()),
        "eligible_optical_fraction": float(sensor_valid.mean()),
        "asset_licenses": {"image": image_stac["license"], "label": label_stac["license"]},
    }
    if coverage < policy["minimum_eligible_tile_fraction"]:
        return {**row, "status": "INSUFFICIENT_ALIGNED_COVERAGE"}
    truth = np.where(valid, water_fraction >= policy["water_reference_fraction_at_least"], IGNORE).astype("uint8")
    predictions = {
        method: np.where(valid, threshold_water(index, policy["threshold"]), IGNORE).astype("uint8")
        for method, index in indices.items()
    }
    if masks is not None:
        profile.update(count=3, dtype="uint8", nodata=IGNORE, compress="deflate")
        with rasterio.open(masks / f"{chip}.tif", "w", **profile) as output:
            output.write(np.stack([truth, *(predictions[method] for method in METHODS)]))
            output.descriptions = ("reference", *METHODS)
    metrics = {
        method: {
            **metrics_from_counts(confusion_counts(truth, prediction)),
            **boundary_metrics(truth, prediction, tolerance=policy["boundary_tolerance_pixels"]),
        }
        for method, prediction in predictions.items()
    }
    return {**row, "status": "SCORED", "metrics": metrics}


def _aggregate(rows: list[dict]) -> dict:
    scored = [row for row in rows if row["status"] == "SCORED"]
    counts_keys = ("true_positive", "true_negative", "false_positive", "false_negative", "valid_pixels")
    metrics = {}
    for method in METHODS:
        total = Counter(dict.fromkeys(counts_keys, 0))
        boundaries = []
        for row in scored:
            chip_metrics = row["metrics"][method]
            total.update({key: chip_metrics[key] for key in counts_keys})
            if chip_metrics["boundary_f1"] is not None:
                boundaries.append(chip_metrics["boundary_f1"])
        metrics[method] = {
            **metrics_from_counts(dict(total)),
            "mean_boundary_f1": float(np.mean(boundaries)) if boundaries else None,
            "boundary_scored_chips": len(boundaries),
        }
    return {"chips_attempted": len(rows), "chips_scored": len(scored), "metrics": metrics}


def evaluate(root: Path, *, masks: Path | None = None) -> dict:
    inputs = _json(root / "INPUTS.v1.json")
    files = inputs["files"]
    for name, item in files.items():
        if Path(name).name != name or sha256_file(root / name) != item["sha256"]:
            raise ValueError(f"FloodPlanet input hash differs: {name}")
    scope = _json(root / "SCOPE.v1.json")
    codec = _json(root / "PUBLISHER_LABEL_RULE.json")
    if codec["invalid"] != 0 or codec["non_water"] != 1 or codec["water"] != 2:
        raise ValueError("unexpected FloodPlanet binary label interpretation")
    policy = scope["policy"]
    event_dates = {name: data["date"] for name, data in inputs["events"].items()}
    if scope["events"] != event_dates or policy["threshold"] != 0 or policy["boundary_tolerance_pixels"] != 3:
        raise ValueError("inputs do not match the frozen evaluation scope")
    if masks is not None:
        masks.mkdir(parents=True, exist_ok=False)
    tiles = []
    for event, data in sorted(inputs["events"].items()):
        if len(data["tiles"]) != 6:
            raise ValueError(f"expected six frozen publisher pairs for {event}")
        for chip, assets in sorted(data["tiles"].items()):
            if not set(assets.values()) <= files.keys():
                raise ValueError(f"tile refers to unverified assets: {chip}")
            tiles.append(_tile(root, assets, event, chip, data["date"], policy, masks))
    return {
        "schema_version": 1, "target": scope["target"],
        "scope": scope, "inputs_sha256": sha256_file(root / "INPUTS.v1.json"),
        "dependencies": {package: version(package) for package in ("numpy", "rasterio")},
        "overall": _aggregate(tiles),
        "events": {event: _aggregate([row for row in tiles if row["event"] == event]) for event in event_dates},
        "tiles": tiles,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--masks", type=Path)
    args = parser.parse_args()
    result = evaluate(args.snapshot, masks=args.masks)
    with args.output.open("x", encoding="utf-8") as output:
        json.dump(result, output, sort_keys=True, indent=2, allow_nan=False)
        output.write("\n")


if __name__ == "__main__":
    main()
