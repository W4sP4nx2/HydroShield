"""Compare fixed Sentinel-1 water rules on a pinned GEOID-Flood held-out sample."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from dataclasses import asdict
from datetime import datetime
from hashlib import sha256
from importlib.metadata import version
import json
from pathlib import Path

import numpy as np
from rasterio.crs import CRS
from rasterio.io import MemoryFile

from hydroshield.evaluation.metrics import confusion_counts, metrics_from_counts
from hydroshield.pipelines.stage_geoid_flood_reference import (
    CATALOG, DATASET, INDEX, REVISION, SOURCE_HASHES, Member,
    find_members, select_tiles, verified_file,
)


FIXED_VH_DB = -20.0
OTSU_BINS = 256
IGNORE = 255
WATER = 1
FLOOD = 2


def otsu_threshold(values: np.ndarray) -> float:
    if not values.size or not np.isfinite(values).all() or values.min() == values.max():
        raise ValueError("Otsu threshold requires nonconstant finite radar measurements")
    counts, edges = np.histogram(values, bins=OTSU_BINS)
    counts = counts.astype(np.float64)
    midpoints = (edges[:-1] + edges[1:]) / 2
    weights = np.cumsum(counts)
    total = weights[-1]
    moment = np.cumsum(counts * midpoints)
    eligible = (weights > 0) & (weights < total)
    separation = np.zeros(OTSU_BINS)
    left, right = weights[eligible], total - weights[eligible]
    separation[eligible] = left * right * (moment[eligible] / left - (moment[-1] - moment[eligible]) / right) ** 2
    return float(edges[int(np.argmax(separation)) + 1])


def read_raster(root: Path, member: Member, role: str) -> tuple[np.ndarray, tuple, list[str]]:
    data = verified_file(root / "rasters" / member.path, member.sha256)
    if len(data) != member.size:
        raise ValueError(f"incorrect member size for {role}")
    with MemoryFile(data) as memory, memory.open() as source:
        grid = (source.crs, source.transform, source.shape)
        if role in ("s1rtc_pre", "s1rtc_post"):
            if source.descriptions != ("VV", "VH") or source.dtypes != ("float32", "float32"):
                raise ValueError(f"unexpected RTC bands or dtype in {member.path}")
            products = json.loads(source.tags()["SOURCE_PRODUCTS"])
            return source.read(2, masked=True).filled(np.nan), grid, products
        if source.descriptions != (role,) or source.dtypes != ("uint8",):
            raise ValueError(f"unexpected categorical band or dtype in {member.path}")
        return source.read(1), grid, []


def binary_targets(labels: np.ndarray, eligibility: np.ndarray) -> dict[str, np.ndarray]:
    if not set(np.unique(labels)) <= {0, WATER, FLOOD, IGNORE}:
        raise ValueError("the reference contains unknown label values")
    valid = eligibility & (labels != IGNORE)
    return {
        "surface_water": np.where(valid, (labels == WATER) | (labels == FLOOD), IGNORE),
        "flooded_water": np.where(valid, labels == FLOOD, IGNORE),
    }


def score_tile(pre: np.ndarray, post: np.ndarray, labels: np.ndarray, mapped: np.ndarray) -> dict:
    if not set(np.unique(mapped)) <= {0, 1}:
        raise ValueError("the reference validity layer must be binary")
    sensor_valid = np.isfinite(pre) & (pre > 0) & np.isfinite(post) & (post > 0)
    pre_db = 10 * np.log10(np.where(sensor_valid, pre, np.nan))
    post_db = 10 * np.log10(np.where(sensor_valid, post, np.nan))
    pre_otsu, post_otsu = otsu_threshold(pre_db[sensor_valid]), otsu_threshold(post_db[sensor_valid])
    fixed_post = post_db < FIXED_VH_DB
    otsu_post = post_db < post_otsu
    absent = np.zeros(labels.shape, dtype=bool)
    predictions = {
        "surface_water": {"no_water": absent, "fixed_post": fixed_post, "otsu_post": otsu_post},
        "flooded_water": {
            "no_flood": absent, "fixed_post": fixed_post,
            "fixed_transition": (pre_db >= FIXED_VH_DB) & fixed_post,
            "otsu_transition": (pre_db >= pre_otsu) & otsu_post,
        },
    }
    targets = binary_targets(labels, sensor_valid & (mapped == 1))
    valid = targets["surface_water"] != IGNORE
    return {
        "scored_pixels": int(valid.sum()),
        "expected_pixels": int(labels.size),
        "label_pixels": {str(value): int(np.count_nonzero(valid & (labels == value))) for value in (0, WATER, FLOOD)},
        "otsu_db": {"pre": pre_otsu, "post": post_otsu},
        "counts": {
            target: {method: confusion_counts(targets[target], mask) for method, mask in methods.items()}
            for target, methods in predictions.items()
        },
    }


def acquisition(member: Member) -> datetime:
    stamp = Path(member.path).stem.rsplit("_", 1)[1]
    return datetime.strptime(stamp, "%Y%m%dT%H%M%S")


def measure(root: Path, tile: dict, assets: dict[str, Member]) -> dict:
    rasters = {role: read_raster(root, asset, role) for role, asset in assets.items()}
    grid = rasters["label"][1]
    if any(row[1] != grid for row in rasters.values()):
        raise ValueError("the pre/post and categorical grids differ")
    crs, affine, shape = grid
    if (crs != CRS.from_string(tile["utm_crs"]) or shape != (1024, 1024)
            or not np.allclose((affine.a, affine.b, affine.d, affine.e), (10, 0, 0, -10), atol=1e-7, rtol=0)):
        raise ValueError("expected the publisher's native 10 m event UTM grid")
    for date in ("pre", "post"):
        if set(rasters[f"s1rtc_{date}"][2]) != set(tile[f"s1_{date}_products"]):
            raise ValueError(f"{date}-event RTC product differs from the catalogue")
    before, after = (acquisition(assets[f"s1rtc_{date}"]) for date in ("pre", "post"))
    if after <= before:
        raise ValueError("the post-event radar acquisition must follow the pre-event acquisition")
    event_time = datetime.fromisoformat(tile["event_time"])
    delineation = datetime.fromisoformat(tile["delineation_time_post"])
    return {
        **tile, **score_tile(*(rasters[key][0] for key in ("s1rtc_pre", "s1rtc_post", "label", "validity"))),
        "pre_utc": before.isoformat() + "Z", "post_utc": after.isoformat() + "Z",
        "pre_to_post_days": (after - before).total_seconds() / 86_400,
        "event_to_post_days": (after - event_time).total_seconds() / 86_400,
        "post_minus_delineation_hours": (after - delineation).total_seconds() / 3600,
    }


def aggregate(tiles: list[dict]) -> dict:
    counts = defaultdict(lambda: defaultdict(Counter))
    for tile in tiles:
        for target, methods in tile["counts"].items():
            for method, values in methods.items():
                counts[target][method].update(values)
    return {
        "tiles": len(tiles),
        "scored_pixels": sum(tile["scored_pixels"] for tile in tiles),
        "expected_pixels": sum(tile["expected_pixels"] for tile in tiles),
        "metrics": {target: {method: metrics_from_counts(values) for method, values in methods.items()}
                    for target, methods in counts.items()},
    }


def evaluate(root: Path) -> dict:
    manifest_bytes = (root / "inputs.json").read_bytes()
    manifest = json.loads(manifest_bytes)
    catalog = verified_file(root / Path(CATALOG).name, SOURCE_HASHES[CATALOG])
    index = verified_file(root / INDEX, SOURCE_HASHES[INDEX])
    tiles, excluded_events = select_tiles(catalog)
    members = find_members(index, set(tiles))
    inventory = {
        tile: {**item, "assets": {role: asdict(member) for role, member in members[tile].items()}}
        for tile, item in tiles.items()
    }
    if manifest["revision"] != REVISION or manifest["tiles"] != inventory:
        raise ValueError("the staged manifest differs from the fixed publisher selection")
    observed = {tile: measure(root, item, members[tile]) for tile, item in tiles.items()}
    by_event = defaultdict(list)
    for item in observed.values():
        by_event[item["event_id"]].append(item)
    events = {event: aggregate(samples) for event, samples in by_event.items()}
    pooled = aggregate(list(observed.values()))
    macro = {}
    for target, methods in pooled["metrics"].items():
        macro[target] = {}
        for method in methods:
            values = [event["metrics"][target][method]["water_iou"] for event in events.values()]
            defined = [value for value in values if value is not None]
            macro[target][method] = {
                "mean_iou": float(np.mean(defined)) if defined else None,
                "activations_with_defined_iou": len(defined),
            }
    return {
        "schema_version": 1,
        "evidence_class": "heldout_public_satellite_threshold_reference",
        "dataset": DATASET, "dataset_revision": REVISION, "license": "CC-BY-4.0",
        "attribution": ["GEOID-Flood compilation by LINKS Foundation", "Modified Copernicus Sentinel-1 data",
                        "Copernicus Emergency Management Service Rapid Mapping products, © European Union"],
        "staged_inputs_sha256": sha256(manifest_bytes).hexdigest(),
        "evaluator_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "fixed_vh_db": FIXED_VH_DB, "otsu_bins": OTSU_BINS,
        "excluded_events_below_catalogue_coverage": excluded_events,
        "dependencies": {package: version(package) for package in ("numpy", "pandas", "pyarrow", "rasterio")},
        "pooled": pooled,
        "event_macro_iou": macro,
        "by_event": events,
        "by_tile": observed,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    outcome = evaluate(args.data_root)
    with args.output.open("x", encoding="utf-8") as stream:
        stream.write(json.dumps(outcome, indent=2, sort_keys=True, allow_nan=False) + "\n")
    print(f"Scored {outcome['pooled']['tiles']} tiles across {len(outcome['by_event'])} activations.")


if __name__ == "__main__":
    main()
