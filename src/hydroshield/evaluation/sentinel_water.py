"""Offline, frozen Sentinel-2 comparison. No training or runtime data downloads."""
from __future__ import annotations

import argparse
import csv
import hashlib
from importlib.metadata import version
import json
from pathlib import Path
import tempfile

import numpy as np
import rasterio

from hydroshield.evaluation import floodplanet_pilot as reference
from hydroshield.evaluation.metrics import (
    _dilate, _interface, boundary_metrics, confusion_counts, metrics_from_counts,
)
from hydroshield.pipelines.prepare_satellite_context import sha256_file

WEIGHTS = "PM_model_2.3.4_7ds_smp_convnextv2_nano_PT_state.safetensors"
MODEL_SHA = "32d2571dfa7c45e4d723805b582fe03cc57df4dbea08e1d7fcfbb81930d28816"
SOURCES = {
    "INPUTS.v1.json": "c93fb1b1a6dd9a9b5de1907398fa9fafb42537125455f47fa03056e9ae1c69d8",
    "SCOPE.v1.json": "d9edd14ecb8f7513d51b723cb4ac3c89c83e321bb59ea8916ff3dafb495afa41",
    "PUBLISHER_LABEL_RULE.json": "acbad00fdb9e5b7f453c5a511099d11dce2b9369bcbe6d2d5e3efbf2e5f37dd8",
    "FLOODPLANET_SCORECARD.v1.json": "171c1b0ceaf75beaf26a1be869c26fb0dcd34395d0e458b3f6e5ae9130fc12cb",
}
METHODS = ("NDWI", "MNDWI", "OmniWaterMask_v2_network")
REMOVED = {"BOL_1417": 15, "BOL_534": 2}
IGNORE = 255


def _network(path: Path):
    if path.name != WEIGHTS or sha256_file(path) != MODEL_SHA:
        raise ValueError("unexpected OmniWaterMask v2 model")
    import segmentation_models_pytorch as smp
    from safetensors.torch import load_file
    model = smp.Unet(encoder_name="tu-convnextv2_nano", encoder_weights=None, in_channels=4, classes=2)
    model.load_state_dict(load_file(path, device="cpu"), strict=True)
    return model.eval()


def _standardise(bands: np.ndarray):
    import torch
    if bands.ndim != 3 or bands.shape[0] != 4 or not np.isfinite(bands).all() or (bands < 0).any():
        raise ValueError("expected four finite nonnegative RGB + NIR bands")
    x = torch.as_tensor(bands, dtype=torch.float32)
    valid = x > 0
    n = valid.sum((-2, -1), keepdim=True)
    if (n == 0).any():
        raise ValueError("empty spectral band")
    mean = x.sum((-2, -1), keepdim=True) / n
    centered = (x - mean).masked_fill(~valid, 0)
    std = (centered.square().sum((-2, -1), keepdim=True) / n).sqrt()
    return (centered / std.masked_fill(std == 0, 1)).unsqueeze(0)


def _predict(model, bands: np.ndarray) -> np.ndarray:
    import torch
    with torch.inference_mode():
        logits = model(_standardise(bands))
        if logits.shape != (1, 2, *bands.shape[1:]) or not torch.isfinite(logits).all():
            raise ValueError("invalid segmentation logits")
        water = (logits[0, 1] > logits[0, 0]).numpy()
    return np.where((bands > 0).all(axis=0), water, IGNORE).astype("uint8")


def _groups(bands: np.ndarray, truth: np.ndarray) -> dict[str, np.ndarray]:
    valid = truth != IGNORE
    rgb = (bands[:3] * (255.0 / 3000.0)).clip(0, 255).mean(axis=0)
    windows = np.lib.stride_tricks.sliding_window_view
    interior = np.pad(windows(valid, (3, 3)).all((-2, -1)), 1)
    boundaries = _interface(truth == 1, valid) & interior
    low = np.pad(np.ptp(windows(rgb, (3, 3)), axis=(-2, -1)) <= 15, 1)
    return {"low": boundaries & low, "higher": boundaries & ~low}


def _metrics(truth: np.ndarray, pred: np.ndarray, groups: dict) -> dict:
    valid = truth != IGNORE
    nearby = _dilate(_interface(pred == 1, valid), 3)
    record = {**metrics_from_counts(confusion_counts(truth, pred)),
              **boundary_metrics(truth, pred, tolerance=3)}
    for name, select in groups.items():
        record[name + "_hits"] = int((nearby & select).sum())
        record[name + "_support"] = int(select.sum())
    return record


def _aggregate(rows: list[dict]) -> dict:
    scores = [r["metrics"] for r in rows if r["status"] == "SCORED"]
    result = {}
    for method in METHODS:
        group = [s[method] for s in scores]
        counts = ("true_positive", "true_negative", "false_positive", "false_negative", "valid_pixels")
        totals = metrics_from_counts({k: sum(s[k] for s in group) for k in counts})
        f1 = [s["boundary_f1"] for s in group if s["boundary_f1"] is not None]
        totals.update(mean_boundary_f1=float(np.mean(f1)) if f1 else None, boundary_chips=len(f1))
        for name in ("low", "higher"):
            n = totals[name + "_support"] = sum(s[name + "_support"] for s in group)
            h = totals[name + "_hits"] = sum(s[name + "_hits"] for s in group)
            totals[name + "_recall"] = h / n if n else None
        result[method] = totals
    return {"attempted": len(rows), "scored": len(scores), "metrics": result}


def _inputs(root: Path, mask_dir: Path, row: dict):
    chip = row["chip"]
    metadata = json.loads((root / (chip + "_s2.json")).read_bytes())["properties"]
    names = [b["description"].lower().strip() for b in metadata["eo:bands"]]
    ids = [names.index(name) + 1 for name in ("red", "green", "blue", "nir")]
    if ids != [3, 2, 1, 7] or metadata["Image source"] != "Sentinel-2":
        raise ValueError("band or sensor mismatch")
    with rasterio.open(root / (chip + "_s2.tif")) as image, rasterio.open(mask_dir / (chip + ".tif")) as mask:
        if (image.transform != mask.transform or image.crs != mask.crs or image.shape != mask.shape
                or mask.descriptions != ("reference", "NDWI", "MNDWI") or image.nodata != 0):
            raise ValueError("invalid image or mask grid")
        bands = image.read(ids)
        truth, ndwi, mndwi = mask.read()
        profile = image.profile.copy()
    missing = ~((bands > 0) & np.isfinite(bands)).all(axis=0)
    dropped = int((missing & (truth != IGNORE)).sum())
    truth[missing] = IGNORE
    if dropped != REMOVED.get(chip, 0) or (truth != IGNORE).mean() < 0.5:
        raise ValueError("common footprint differs from the preflight")
    return bands, truth, ndwi, mndwi, profile, dropped


def evaluate(root: Path, weights: Path, masks: Path | None = None) -> dict:
    for file, digest in SOURCES.items():
        if sha256_file(root / file) != digest:
            raise ValueError(f"unexpected FloodPlanet input {file}")
    model = _network(weights)
    ledger = []
    with tempfile.TemporaryDirectory() as temp:
        native = Path(temp) / "native"
        baseline = reference.evaluate(root, masks=native)
        saved = json.loads((root / "FLOODPLANET_SCORECARD.v1.json").read_bytes())
        if baseline != saved:
            raise ValueError("baseline reproduction failed")
        cases = {r["chip"]: _inputs(root, native, r) for r in baseline["tiles"] if r["status"] == "SCORED"}
        if masks is not None:
            masks.mkdir(parents=True, exist_ok=False)
        for source in baseline["tiles"]:
            row = {k: source[k] for k in ("chip", "event", "date", "status", "aligned_eligible_fraction")}
            ledger.append(row)
            chip = row["chip"]
            if chip not in cases:
                continue
            bands, truth, ndwi, mndwi, profile, dropped = cases[chip]
            prediction = _predict(model, bands)
            groups = _groups(bands, truth)
            row.update(extra_missing=dropped, common_fraction=float((truth != IGNORE).mean()),
                       crs=str(profile["crs"]), transform=list(profile["transform"])[:6],
                       shape=list(prediction.shape), mask_sha256=hashlib.sha256(prediction.tobytes()).hexdigest())
            row["metrics"] = {k: _metrics(truth, v, groups)
                              for k, v in zip(METHODS, (ndwi, mndwi, prediction), strict=True)}
            if masks is not None:
                profile.update(count=1, dtype="uint8", compress="deflate", nodata=IGNORE)
                with rasterio.open(masks / f"{chip}.tif", "w", **profile) as dest:
                    dest.write(prediction, 1)
                    dest.set_band_description(1, METHODS[-1])
    return {
        "schema": 1, "status": "RESEARCH_ONLY", "model_sha256": MODEL_SHA,
        "model_revision": "NickWright/OmniWaterMask@9f507f340fb89b375384e908f0fc6b65c9921983",
        "model_file": WEIGHTS, "inputs": SOURCES, "fitting": False, "training_overlap": "unverified",
        "plan_sha256": "b23b5576555e230b1d5c057848bd62d07e40fea01d2d7d15b4d169203c5beefe",
        "coverage_correction_sha256": "761b3b1b1a6b3632c288d70fa5521c4434965150eaefd957ef1389a3b00e5d58",
        "dependencies": {p: version(p) for p in ("torch", "numpy", "rasterio", "timm",
                                                 "safetensors", "torchvision", "segmentation-models-pytorch")},
        "target": baseline["target"], "pooled": _aggregate(ledger), "chips": ledger,
        "events": {e: _aggregate([r for r in ledger if r["event"] == e]) for e in baseline["events"]},
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--masks", type=Path)
    args = parser.parse_args()
    import torch
    torch.set_num_threads(1)
    snapshot = args.data_root / "data/evidence/floodplanet-optical-pilot-v1"
    weights = args.data_root / "models/omniwatermask-v2-9f507f3" / WEIGHTS
    args.output.mkdir(parents=True, exist_ok=False)
    result = evaluate(snapshot, weights, args.masks)
    (args.output / "scores.json").write_text(json.dumps(result, sort_keys=True, indent=2, allow_nan=False) + "\n")
    with (args.output / "chips.csv").open("x", encoding="utf-8", newline="") as output:
        columns = ["event", "date", "chip", "status", "method", "valid_pixels", "extra_missing",
                   "true_positive", "false_positive", "false_negative", "water_iou", "boundary_f1",
                   "low_hits", "low_support", "higher_hits", "higher_support"]
        writer = csv.DictWriter(output, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        for row in result["chips"]:
            for name, scores in row.get("metrics", {"": {}}).items():
                writer.writerow({**row, "method": name, **scores})


if __name__ == "__main__":
    main()
