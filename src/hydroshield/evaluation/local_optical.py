"""Frozen local SegFormer-B0 transfer diagnostic for ADR-017, without fitting."""

from __future__ import annotations

from collections import Counter
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

import numpy as np
from PIL import Image
import rasterio
from rasterio.warp import Resampling, reproject

from hydroshield.evaluation import floodplanet_pilot, rosebud, sentinel_water
from hydroshield.evaluation.metrics import (
    boundary_metrics,
    metrics_from_counts,
    segmentation_metrics,
)
from hydroshield.evaluation.photi_lakeice_ade20k import (
    CHECKPOINT,
    REVISION,
    WATER_CLASSES,
    _verified_model_files,
)
from hydroshield.evaluation.photi_lakeice_onnx_reference import EXPECTED_SHAPES, _mask
from hydroshield.evaluation.rosebud_reference import _verified_graphs
from hydroshield.pipelines.prepare_satellite_context import sha256_file, valid_scl_mask

SCENE = "S2A_22JFR_20261007_0_L2A"
MANIFEST = "de0eaa91ac866a304c8b7de290c857e6371a5069f43364b1ed4154b78df9b260"
METHODS = ("SegFormer-B0", "OmniWaterMask v2", "NDWI", "MNDWI")


def verify(path: Path, digest: str) -> None:
    if sha256_file(path) != digest:
        raise ValueError(f"Unexpected input SHA-256 for {path.name}")


class PublishedWaterMask:
    def __init__(self, models: Path):
        import torch
        import onnxruntime as ort
        from transformers import SegformerImageProcessor

        ort.disable_telemetry_events()
        torch.set_num_threads(2)
        self.torch = torch
        with TemporaryDirectory() as tmp:
            _verified_model_files(models / "segformer-b0-pretrained", Path(tmp))
            self.processor = SegformerImageProcessor.from_pretrained(
                tmp, local_files_only=True
            )
        bindings, graphs = _verified_graphs(
            models / "segformer-b0-published-onnx-reference"
        )
        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        options.inter_op_num_threads = 1
        self.session = ort.InferenceSession(
            graphs["onnx_fp32"], options, providers=["CPUExecutionProvider"]
        )
        self.identity = dict(
            checkpoint=CHECKPOINT,
            revision=REVISION,
            classes=WATER_CLASSES,
            fp32_sha256=bindings["fp32"]["sha256"],
            device="CPU",
        )
        self.times = []

    def __call__(self, rgb: np.ndarray, *, target_shape: tuple[int, int] | None = None) -> np.ndarray:
        start = perf_counter()
        if rgb.dtype != np.uint8 or rgb.ndim != 3 or rgb.shape[2] != 3:
            raise ValueError("Expected uint8 RGB")
        values = self.processor(images=rgb, return_tensors="pt")["pixel_values"]
        (logits,) = self.session.run(["logits"], {"pixel_values": values.numpy()})
        if logits.shape != EXPECTED_SHAPES[0] or not np.isfinite(logits).all():
            raise ValueError("Invalid reference logits")
        mask = _mask(self.processor, self.torch.from_numpy(logits), target_shape or rgb.shape[:2])
        self.times.append(1000 * (perf_counter() - start))
        return mask.astype("uint8")


def aggregate(rows):
    totals = {}
    for method in METHODS:
        metrics = [r["comparison"][method] for r in rows if "comparison" in r]
        counts = Counter()
        for m in metrics:
            counts.update(
                {
                    k: m[k]
                    for k in (
                        "true_positive",
                        "false_positive",
                        "true_negative",
                        "false_negative",
                        "valid_pixels",
                    )
                }
            )
        boundaries = [m["boundary_f1"] for m in metrics if m["boundary_f1"] is not None]
        support = sum(m["low_support"] for m in metrics)
        higher = sum(m["higher_support"] for m in metrics)
        totals[method] = {
            "higher_contrast_boundary_pixels": higher,
            "higher_contrast_recall": sum(m["higher_hits"] for m in metrics) / higher
            if higher
            else None,
            **metrics_from_counts(counts),
            "boundary_scored_chips": len(boundaries),
            "mean_boundary_f1": float(np.mean(boundaries)) if boundaries else None,
            "low_contrast_boundary_pixels": support,
            "low_contrast_recall": sum(m["low_hits"] for m in metrics) / support
            if support
            else None,
        }
    return dict(attempted=len(rows), scored=len(metrics), methods=totals)


def _write_mask(path, profile, mask, name="SegFormer-B0"):
    profile.update(
        count=1, dtype="uint8", nodata=255, compress="deflate", photometric="MINISBLACK"
    )
    with rasterio.open(path, "w", **profile) as dest:
        dest.write(mask, 1)
        dest.descriptions = (f"{name} open water, 1 water / 0 other / 255 excluded",)


def benchmark(root: Path, out: Path, predict, weights: Path) -> dict:
    for name, digest in sentinel_water.SOURCES.items():
        verify(root / name, digest)
    network = sentinel_water._network(weights)
    # Regenerate aligned references from verified publisher bytes, never cached predictions.
    with TemporaryDirectory() as tmp:
        aligned = Path(tmp) / "aligned"
        study = floodplanet_pilot.evaluate(root, masks=aligned)
        if study != json.loads((root / "FLOODPLANET_SCORECARD.v1.json").read_bytes()):
            raise ValueError("The archived index reference did not reproduce")
        rows = []
        for item in study["tiles"]:
            chip, event = item["chip"], item["event"]
            row = {
                k: item[k]
                for k in (
                    "event",
                    "chip",
                    "date",
                    "status",
                    "aligned_eligible_fraction",
                )
            }
            rows.append(row)
            if item["status"] != "SCORED":
                continue
            bands, truth, ndwi, mndwi, profile, dropped = sentinel_water._inputs(
                root, aligned, item
            )
            row.update(
                common_coverage=float((truth != 255).mean()), missing_rgb_nir=dropped
            )
            rgb_dn = bands[:3]
            omni = sentinel_water._predict(network, bands)
            row["omni_native_sha256"] = sha256(omni.tobytes()).hexdigest()
            groups = sentinel_water._groups(bands, truth)
            rgb = (
                np.rint(np.clip(np.nan_to_num(rgb_dn) / 3000, 0, 1) * 255)
                .astype("uint8")
                .transpose(1, 2, 0)
            )
            predicted = predict(rgb)
            predicted[truth == 255] = 255
            row["comparison"] = {
                name: sentinel_water._metrics(truth, mask, groups)
                for name, mask in zip(
                    METHODS, (predicted, omni, ndwi, mndwi), strict=True
                )
            }
            _write_mask(out / f"{chip}.tif", profile, predicted)
            _write_mask(out / f"omni-{chip}.tif", profile, omni, "OmniWaterMask v2")
            if not any(r["event"] == event and "preview" in r for r in rows):
                row["preview"] = f"{event}.png"
                preview(
                    out / row["preview"],
                    rgb,
                    [truth, predicted, omni, ndwi, mndwi],
                    truth != 255,
                )
    return {
        "water_model": {
            "file": sentinel_water.WEIGHTS,
            "sha256": sentinel_water.MODEL_SHA,
            "revision": "9f507f340fb89b375384e908f0fc6b65c9921983",
            "training_overlap": "unverified",
            "network_only": True,
        },
        "source": study["inputs_sha256"],
        "chips": rows,
        "overall": aggregate(rows),
        "events": {
            e: aggregate([r for r in rows if r["event"] == e]) for e in study["events"]
        },
        "attribution": json.loads((root / "PUBLISHER_LABEL_RULE.json").read_bytes())[
            "attribution"
        ],
        "licence": "CC-BY-SA-4.0",
        "target": study["target"],
    }


def preview(path, rgb, masks, valid):
    panels = [rgb]
    for mask in masks:
        panel = np.where(
            (mask == 1)[..., None], [21, 155, 196], [231, 232, 221]
        ).astype("uint8")
        panel[~valid] = [58, 65, 73]
        panels.append(panel)
    Image.fromarray(np.concatenate(panels, axis=1)).save(path)


def blumenau(folder: Path, out: Path, predict) -> dict:
    meta = folder / "CAMPAIGN_MANIFEST.v1.json"
    verify(meta, MANIFEST)
    (item,) = [
        r for r in json.loads(meta.read_bytes())["imagery"] if r["scene_id"] == SCENE
    ]
    for role in ("rgb", "scl"):
        verify(folder / item[role]["path"], item[role]["sha256"])
    with (
        rasterio.open(folder / item["rgb"]["path"]) as ds,
        rasterio.open(folder / item["scl"]["path"]) as scl,
    ):
        profile = ds.profile
        rgb = ds.read().transpose(1, 2, 0)
        labels = np.zeros(ds.shape, dtype="uint8")
        reproject(
            rasterio.band(scl, 1),
            labels,
            dst_transform=ds.transform,
            dst_crs=ds.crs,
            resampling=Resampling.nearest,
            dst_nodata=0,
        )
    valid = valid_scl_mask(labels)
    mask = np.full(valid.shape, 255, dtype="uint8")
    for y in range(0, len(valid), 512):
        for x in range(0, valid.shape[1], 512):
            idx = np.s_[y : y + 512, x : x + 512]
            if not valid[idx].any():
                continue
            h, w = valid[idx].shape
            block = np.pad(
                rgb[idx], ((0, 512 - h), (0, 512 - w), (0, 0)), mode="reflect"
            )
            mask[idx] = np.where(valid[idx], predict(block)[:h, :w], 255)
    _write_mask(out / "blumenau.tif", profile, mask)
    coverage = float(valid.mean())
    preview(out / "blumenau.png", rgb[::4, ::4], [mask[::4, ::4]], valid[::4, ::4])
    return dict(
        scene=SCENE,
        acquired=item["acquired_at_utc"],
        rgb_sha256=item["rgb"]["sha256"],
        scl_sha256=item["scl"]["sha256"],
        valid_pixels=int(valid.sum()),
        total_pixels=valid.size,
        coverage=coverage,
        predicted_water_pixels=int((mask == 1).sum()),
        mask_sha256=sha256_file(out / "blumenau.tif"),
        water_iou=None,
        scene_estimate=None if coverage < 0.5 else float(mask[valid].mean()),
        status="LOW_COVERAGE" if coverage < 0.5 else "UNLABELLED",
    )


def camera(data: Path, out: Path, predict) -> dict:
    with rosebud._verified_archive(data / "data/raw/rosebud/ROSEBUD-SD.zip") as archive:
        group, frame, raw, truth = next(rosebud._frames(archive))
    with Image.open(BytesIO(raw)) as image:
        rgb = np.array(image)
    mask = predict(rgb)
    Image.fromarray(mask).save(out / "camera-mask.png")
    preview(out / "camera.png", rgb, [truth, mask], truth != 255)
    return dict(
        group=group,
        frame=frame,
        frame_sha256=sha256(raw).hexdigest(),
        mask_sha256=sha256_file(out / "camera-mask.png"),
        water_fraction=float(mask.mean()),
        **segmentation_metrics(truth, mask),
        **boundary_metrics(truth, mask),
    )


def run(data: Path, out: Path) -> dict:
    model = PublishedWaterMask(data / "models")
    evidence = data / "data/evidence"
    results = dict(
        model=model.identity,
        camera=camera(data, out, model),
        satellite=blumenau(evidence / "blumenau-2026-10-v1", out, model),
        benchmark=benchmark(
            evidence / "floodplanet-optical-pilot-v1",
            out,
            model,
            data / "models/omniwatermask-v2-9f507f3" / sentinel_water.WEIGHTS,
        ),
    )
    results["inference"] = dict(
        calls=len(model.times),
        elapsed_ms=sum(model.times),
        p50_ms=float(np.median(model.times)),
        p95_ms=float(np.percentile(model.times, 95)),
    )
    return results
