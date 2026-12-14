"""Build a revision-bound image/mask EDA receipt for segmentation training.

This is a pre-training engineering gate. It verifies every referenced image and
mask with the shared preprocessing contract, records split and quality
distributions, and writes deterministic reverse-normalized overlays. Passing
this gate permits only the named exploratory learnability experiment; it does
not establish capture-independent generalization or target-site validity.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path
from typing import Any, Iterable

import cv2
import numpy as np
import pandas as pd

from backend.app.vision.preprocess import (
    PreprocessConfig,
    bgr_to_rgb,
    inspect_frame_quality,
    letterbox_mask,
    overlay_water_mask,
    preprocess_rgb_image,
    read_bgr_image,
)
from hydroshield.data_contract import DataContract, resolve_dataset_path
from hydroshield.manifest import audit_manifest, load_binary_mask, read_manifest


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _summary(values: Iterable[float]) -> dict[str, float | None]:
    array = np.asarray(list(values), dtype=np.float64)
    if array.size == 0:
        return {key: None for key in ("min", "p05", "median", "p95", "max")}
    return {
        "min": float(np.min(array)),
        "p05": float(np.quantile(array, 0.05)),
        "median": float(np.median(array)),
        "p95": float(np.quantile(array, 0.95)),
        "max": float(np.max(array)),
    }


def _condition_tokens(value: str) -> list[str]:
    normalized = value.replace(",", ";").replace("|", ";")
    return [token.strip() for token in normalized.split(";") if token.strip()]


def build_vision_eda(
    *,
    manifest_path: Path,
    contract_path: Path,
    output_root: Path,
    overlays_per_split: int = 2,
    image_size: int = 512,
) -> dict[str, Any]:
    if overlays_per_split < 1:
        raise ValueError("overlays_per_split must be positive")
    contract = DataContract.from_yaml(contract_path)
    audit = audit_manifest(
        manifest_path,
        contract,
        check_files=True,
        check_duplicates=False,
    )
    if not audit.ok:
        raise ValueError(f"manifest audit failed before vision EDA: {audit.to_dict()}")

    frame = read_manifest(manifest_path)
    frame = frame.loc[
        frame["modality"].eq("image") & ~frame["split"].eq("excluded")
    ].copy()
    if frame.empty:
        raise ValueError("vision EDA requires image rows")
    expected_splits = {"train", "calibration", "test"}
    observed_splits = set(frame["split"].astype(str))
    missing_splits = sorted(expected_splits - observed_splits)

    config = PreprocessConfig(image_size=image_size)
    rows: list[dict[str, Any]] = []
    condition_counts: Counter[str] = Counter()
    overlay_rows: list[dict[str, str]] = []
    selected_ids = {
        split: set(
            frame.loc[frame["split"].eq(split)]
            .sort_values("sample_id")
            .head(overlays_per_split)["sample_id"]
            .astype(str)
        )
        for split in sorted(expected_splits)
    }

    output_root.mkdir(parents=True, exist_ok=True)
    overlay_root = output_root / "overlays"
    for row in frame.sort_values(["split", "sample_id"]).to_dict("records"):
        sample_id = str(row["sample_id"])
        split = str(row["split"])
        dataset = str(row["dataset"])
        mapping = contract.mask_mappings.get(dataset)
        if mapping is None:
            raise ValueError(f"dataset {dataset!r} has no mask mapping")
        image_path = resolve_dataset_path(row["file_path"], manifest_path)
        mask_path = resolve_dataset_path(row["mask_path"], manifest_path)
        image_rgb = bgr_to_rgb(read_bgr_image(image_path))
        quality = inspect_frame_quality(image_rgb, config)
        binary_mask = load_binary_mask(mask_path, mapping)
        valid = binary_mask != mapping.output_ignore_value
        valid_pixels = int(np.count_nonzero(valid))
        if valid_pixels == 0:
            raise ValueError(f"sample {sample_id!r} has no valid mask pixels")
        water_fraction = float(np.count_nonzero(binary_mask[valid] == 1) / valid_pixels)
        conditions = _condition_tokens(str(row.get("condition_tags", "")))
        condition_counts.update(conditions)
        rows.append(
            {
                "sample_id": sample_id,
                "split": split,
                "group_id": str(row["group_id"]),
                "pixel_variance": quality.variance,
                "white_fraction": quality.white_fraction,
                "sensor_degraded": quality.degraded,
                "degraded_reasons": "; ".join(quality.degraded_reasons),
                "water_fraction": water_fraction,
                "valid_mask_pixels": valid_pixels,
                "condition_tags": ";".join(conditions),
            }
        )
        if sample_id not in selected_ids.get(split, set()):
            continue
        prepared = preprocess_rgb_image(image_rgb, config, reject_degraded=False)
        resized_mask = letterbox_mask(
            binary_mask,
            prepared.transform,
            ignore_value=config.mask_ignore_value,
        )
        overlay_rgb = overlay_water_mask(prepared.tensor, resized_mask)
        overlay_path = overlay_root / split / f"{sample_id}.png"
        overlay_path.parent.mkdir(parents=True, exist_ok=True)
        if not cv2.imwrite(str(overlay_path), cv2.cvtColor(overlay_rgb, cv2.COLOR_RGB2BGR)):
            raise OSError(f"failed to write overlay: {overlay_path}")
        overlay_rows.append(
            {
                "sample_id": sample_id,
                "split": split,
                "path": overlay_path.relative_to(output_root).as_posix(),
                "sha256": _sha256(overlay_path),
            }
        )

    metrics = pd.DataFrame(rows)
    metrics_path = output_root / "vision_eda_samples.csv"
    metrics.to_csv(metrics_path, index=False)
    expected_overlay_count = sum(
        min(overlays_per_split, int(frame["split"].eq(split).sum()))
        for split in expected_splits
    )
    degraded_count = int(metrics["sensor_degraded"].sum())
    missing_condition_count = int(metrics["condition_tags"].eq("").sum())
    learnability_gate = bool(
        not missing_splits
        and degraded_count == 0
        and len(overlay_rows) == expected_overlay_count
        and len(metrics) == len(frame)
    )
    report = {
        "schema_version": 1,
        "manifest_sha256": _sha256(manifest_path),
        "contract_sha256": _sha256(contract_path),
        "sample_count": int(len(metrics)),
        "split_counts": {
            str(key): int(value)
            for key, value in metrics["split"].value_counts().sort_index().items()
        },
        "missing_required_splits": missing_splits,
        "sensor_degraded_count": degraded_count,
        "pixel_variance": _summary(metrics["pixel_variance"]),
        "white_fraction": _summary(metrics["white_fraction"]),
        "water_fraction": _summary(metrics["water_fraction"]),
        "condition_tags": {
            "tagged_samples": int(len(metrics) - missing_condition_count),
            "missing_samples": missing_condition_count,
            "counts": dict(sorted(condition_counts.items())),
            "note": (
                "Publisher condition tags are absent; this limits slice analysis "
                "and blocks a generalization claim but does not block the named "
                "exploratory learnability experiment."
            ),
        },
        "overlays": overlay_rows,
        "sample_metrics_csv": metrics_path.name,
        "learnability_data_gate_passed": learnability_gate,
        "generalization_data_gate_passed": False,
        "claim_ceiling": (
            "Exploratory pipeline learnability only; no capture-independent, "
            "target-site, drinking-water-safety or deployment claim."
        ),
    }
    report_path = output_root / "VISION_EDA.json"
    report_path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    if not learnability_gate:
        raise RuntimeError(f"vision EDA learnability gate failed: {report}")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--contract", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--overlays-per-split", type=int, default=2)
    parser.add_argument("--image-size", type=int, default=512)
    args = parser.parse_args()
    report = build_vision_eda(
        manifest_path=args.manifest,
        contract_path=args.contract,
        output_root=args.output_dir,
        overlays_per_split=args.overlays_per_split,
        image_size=args.image_size,
    )
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
