"""Score fixed water indices on held-out Maumee Bay map-reference chips."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path

import numpy as np

from hydroshield.evaluation.metrics import boundary_metrics, metrics_from_counts, confusion_counts
from hydroshield.ndwi import mndwi, ndwi, threshold_water
from hydroshield.pipelines.prepare_satellite_context import sha256_file


REFERENCE_FILES = ("nhd-area.geojson", "nhd-waterbody.geojson")
WATER_TYPES = {390, 436, 460}
IGNORE_TYPES = {466}
UNLABELLED = 255


def _load_inputs(root: Path) -> dict:
    index = json.loads((root / "inputs.json").read_bytes())
    for name, digest in index.items():
        path = root / name
        if path.parent != root or path.resolve().parent != root.resolve() or sha256_file(path) != digest:
            raise ValueError(f"invalid shoreline snapshot input: {name}")
    if not {"scope.json", "RASTER_SOURCES.json", *REFERENCE_FILES} <= index.keys():
        raise ValueError("shoreline snapshot is missing the reference or raster controls")
    return index


def _reference(root: Path) -> dict[int, list[dict]]:
    polygons: dict[int, list[dict]] = defaultdict(list)
    for name in REFERENCE_FILES:
        source = json.loads((root / name).read_bytes())
        if source.get("type") != "FeatureCollection" or source.get("exceededTransferLimit"):
            raise ValueError(f"hydrography response is incomplete: {name}")
        for feature in source["features"]:
            code = feature["properties"]["ftype"]
            shape = feature["geometry"]
            if shape["type"] not in {"Polygon", "MultiPolygon"}:
                raise ValueError("expected only hydrography polygons")
            if code not in WATER_TYPES | IGNORE_TYPES:
                raise ValueError(f"unknown hydrography label type: {code}")
            polygons[UNLABELLED if code in IGNORE_TYPES else 1].append(shape)
    if not polygons[1]:
        raise ValueError("no mapped water polygons in the reference")
    return polygons


def _rasterize_reference(polygons: dict[int, list[dict]], source) -> np.ndarray:
    from rasterio.features import rasterize
    from rasterio.warp import transform_geom

    # Burn separately so the original order of wetland and water features cannot affect the result.
    layers = {}
    for label, shapes in polygons.items():
        layers[label] = rasterize(
            ((transform_geom("EPSG:4326", source.crs, shape), label) for shape in shapes),
            out_shape=source.shape, transform=source.transform, fill=0, dtype="uint8",
        )
    mapped = layers[1]
    if UNLABELLED in layers:
        mapped[layers[UNLABELLED] == UNLABELLED] = UNLABELLED
    return mapped


def _write_masks(path: Path, profile: dict, truth: np.ndarray, predictions: dict[str, np.ndarray]) -> None:
    import rasterio

    profile.update(count=3, dtype="uint8", nodata=UNLABELLED, compress="deflate")
    with rasterio.open(path, "w", **profile) as output:
        output.write(truth, 1)
        for band, prediction in enumerate(predictions.values(), start=2):
            output.write(prediction, band)
        output.descriptions = ("reference", *predictions)


def _score_clip(path: Path, scene_id: str, region: str, polygons: dict, scope: dict, mask_dir: Path | None):
    import rasterio

    with rasterio.open(path) as source:
        tags = source.tags()
        if (
            source.crs is None or source.res != (20, 20)
            or source.descriptions != ("scl", "green", "nir", "swir16")
            or tags.get("scene_id") != scene_id or tags.get("region") != region
        ):
            raise ValueError(f"unexpected raster metadata: {path.name}")
        scl, green, nir, swir = source.read()
        reference = _rasterize_reference(polygons, source)
        profile = source.profile
    quality = scope["quality"]
    mapped_valid = reference != UNLABELLED
    quality_valid = np.isin(scl, list(set(range(12)) - set(quality["excluded_scl"])))
    indices = {"ndwi": ndwi(green, nir), "mndwi": mndwi(green, swir)}
    valid = (
        mapped_valid & quality_valid
        & np.isfinite(indices["ndwi"]) & np.isfinite(indices["mndwi"])
        & (green >= 0) & (nir >= 0) & (swir >= 0)
    )
    classes = [int(np.count_nonzero(valid & (reference == label))) for label in (0, 1)]
    coverage = float(valid.mean())
    row = {
        "clip": path.name, "region": region, "scene_id": scene_id,
        "pixels": int(reference.size), "valid_fraction": coverage,
        "reference_land_pixels": classes[0], "reference_water_pixels": classes[1],
    }
    if coverage < quality["minimum_coverage"] or min(classes) < quality["minimum_pixels_each_class"]:
        return {**row, "status": "EXCLUDED_INSUFFICIENT_USABLE_REFERENCE"}
    truth = np.where(valid, reference, UNLABELLED).astype("uint8")
    predictions = {
        method: np.where(valid, threshold_water(index, scope["threshold"]), UNLABELLED).astype("uint8")
        for method, index in indices.items()
    }
    metrics = {}
    for method, prediction in predictions.items():
        metrics[method] = {
            **metrics_from_counts(confusion_counts(truth, prediction)),
            **boundary_metrics(truth, prediction, tolerance=scope["boundary_tolerance_pixels"]),
        }
    if mask_dir is not None:
        _write_masks(mask_dir / path.name, profile, truth, predictions)
    return {**row, "status": "SCORED", "metrics": metrics}


def evaluate(root: Path, *, mask_dir: Path | None = None) -> dict:
    index = _load_inputs(root)
    scope = json.loads((root / "scope.json").read_bytes())
    sources = json.loads((root / "RASTER_SOURCES.json").read_bytes())
    if scope["threshold"] != 0 or scope["boundary_tolerance_pixels"] != 3:
        raise ValueError("shoreline rules differ from the frozen threshold or boundary tolerance")
    scenes = sources["scenes"]
    if sorted(scene["date"] for scene in scenes.values()) != sorted(scope["dates"]):
        raise ValueError("shoreline scene dates differ from the frozen scope")
    polygons = _reference(root)
    if mask_dir is not None:
        mask_dir.mkdir(parents=True, exist_ok=False)
    rows = []
    for scene_id, scene in sorted(scenes.items()):
        if set(scene["rasters"]) != set(scope["regions"]):
            raise ValueError("raster regions differ from the frozen scope")
        for region, name in sorted(scene["rasters"].items()):
            if name not in index:
                raise ValueError(f"uninventoried raster: {name}")
            row = _score_clip(root / name, scene_id, region, polygons, scope, mask_dir)
            rows.append({"date": scene["date"], **row})
    scored = [row for row in rows if row["status"] == "SCORED"]
    results = {}
    count_keys = ("true_positive", "true_negative", "false_positive", "false_negative", "valid_pixels")
    for method in ("ndwi", "mndwi"):
        counts = Counter(dict.fromkeys(count_keys, 0))
        boundaries = []
        for row in scored:
            item = row["metrics"][method]
            counts.update({key: item[key] for key in count_keys})
            if item["boundary_f1"] is not None:
                boundaries.append(item["boundary_f1"])
        results[method] = {
            **metrics_from_counts(dict(counts)),
            "mean_boundary_f1": float(np.mean(boundaries)) if boundaries else None,
            "boundary_scored_chips": len(boundaries),
        }
    return {
        "schema_version": 1, "study_id": "lake-erie-held-out-static-shoreline-pilot",
        "classification_manifest_sha256": sources["classification_manifest_sha256"],
        "scope": scope, "inputs_sha256": sha256_file(root / "inputs.json"),
        "attempted_chips": len(rows), "scored_chips": len(scored),
        "distinct_scored_regions": sorted({row["region"] for row in scored}),
        "distinct_scored_dates": sorted({row["date"] for row in scored}),
        "metrics": results, "chips": rows,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--mask-dir", type=Path)
    args = parser.parse_args()
    result = evaluate(args.snapshot, mask_dir=args.mask_dir)
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, sort_keys=True, indent=2, allow_nan=False)
        stream.write("\n")


if __name__ == "__main__":
    main()
