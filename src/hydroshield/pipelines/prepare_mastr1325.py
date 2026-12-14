"""Audit an official MaSTr1325 download without inventing capture groups.

The output is an inventory and a readiness receipt, not a training manifest.
MaSTr1325's public archives do not carry site/camera/sequence identifiers, so
this module deliberately leaves grouped train/calibration/test assignment to a
separate, reviewed evidence step.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable
from zipfile import ZipFile

import cv2
import numpy as np
import pandas as pd
from PIL import Image

from backend.app.vision.preprocess import PreprocessConfig, inspect_frame_quality

EXPECTED_MASK_VALUES = frozenset({0, 1, 2, 4})
EXPECTED_SIZE = (512, 384)
SOURCE_URLS = {
    "images": "https://data.vicos.si/borja/mastr1325_dataset/MaSTr1325_images_512x384.zip",
    "masks": "https://data.vicos.si/borja/mastr1325_dataset/MaSTr1325_masks_512x384.zip",
}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def difference_hash(path: Path, size: int = 8) -> str:
    with Image.open(path) as image:
        gray = image.convert("L").resize((size + 1, size), Image.Resampling.BILINEAR)
        values = np.asarray(gray, dtype=np.int16)
    bits = (values[:, 1:] > values[:, :-1]).reshape(-1)
    result = 0
    for bit in bits:
        result = (result << 1) | int(bit)
    return f"{result:0{size * size // 4}x}"


def _zip_members(path: Path, suffix: str) -> set[str]:
    with ZipFile(path) as archive:
        return {
            Path(name).name
            for name in archive.namelist()
            if not name.endswith("/") and Path(name).suffix.lower() == suffix
        }


def _mask_name(image_name: str) -> str:
    return f"{Path(image_name).stem}m.png"


def _duplicate_groups(values: Iterable[tuple[str, str]]) -> list[list[str]]:
    groups: dict[str, list[str]] = defaultdict(list)
    for sample_id, digest in values:
        groups[digest].append(sample_id)
    return sorted(
        (sorted(ids) for ids in groups.values() if len(ids) > 1),
        key=lambda ids: (ids[0], len(ids)),
    )


def audit_mastr1325(
    *,
    bundle_root: Path,
    image_archive: Path,
    mask_archive: Path,
    output_root: Path,
    created_at: datetime | None = None,
) -> dict[str, Any]:
    image_root = bundle_root / "images"
    mask_root = bundle_root / "masks"
    required = (image_root, mask_root, image_archive, mask_archive)
    missing = [str(path) for path in required if not path.exists()]
    if missing:
        raise FileNotFoundError(f"required MaSTr1325 inputs are missing: {missing}")

    image_paths = sorted(image_root.glob("*.jpg"))
    mask_paths = sorted(mask_root.glob("*.png"))
    mask_by_name = {path.name: path for path in mask_paths}
    expected_masks = {_mask_name(path.name) for path in image_paths}
    orphan_masks = sorted(set(mask_by_name) - expected_masks)
    missing_masks = sorted(expected_masks - set(mask_by_name))
    archive_images = _zip_members(image_archive, ".jpg")
    archive_masks = _zip_members(mask_archive, ".png")

    rows: list[dict[str, Any]] = []
    observed_values: Counter[int] = Counter()
    image_hashes: list[tuple[str, str]] = []
    visual_hashes: list[tuple[str, str]] = []
    mask_hashes: list[tuple[str, str]] = []
    invalid_samples: list[str] = []
    degraded_samples: list[str] = []
    quality_config = PreprocessConfig()

    for image_path in image_paths:
        sample_id = image_path.stem
        mask_path = mask_by_name.get(_mask_name(image_path.name))
        if mask_path is None:
            continue
        row: dict[str, Any] = {
            "sample_id": sample_id,
            "file_path": image_path.relative_to(bundle_root).as_posix(),
            "mask_path": mask_path.relative_to(bundle_root).as_posix(),
            "filename_family": "legacy" if sample_id.startswith("old_") else "current",
        }
        try:
            image_bgr = cv2.imread(str(image_path), cv2.IMREAD_COLOR)
            if image_bgr is None:
                raise ValueError("image cannot be decoded")
            image_rgb = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2RGB)
            quality = inspect_frame_quality(image_rgb, quality_config)
            with Image.open(mask_path) as mask_image:
                mask_array = np.asarray(mask_image)
                mask_size = mask_image.size
                mask_mode = mask_image.mode
            if mask_array.ndim != 2:
                raise ValueError("mask is not single-channel")
            values = sorted(int(value) for value in np.unique(mask_array))
            unexpected = sorted(set(values) - EXPECTED_MASK_VALUES)
            if unexpected:
                raise ValueError(f"unexpected mask values: {unexpected}")
            height, width = image_rgb.shape[:2]
            if (width, height) != EXPECTED_SIZE or mask_size != EXPECTED_SIZE:
                raise ValueError(
                    f"unexpected image/mask size: {(width, height)}/{mask_size}"
                )
            if image_rgb.shape[:2] != mask_array.shape:
                raise ValueError("image and mask dimensions differ")
            observed_values.update(values)
            row.update(
                {
                    "width": width,
                    "height": height,
                    "image_mode": "RGB",
                    "mask_mode": mask_mode,
                    "mask_values": ",".join(str(value) for value in values),
                    "pixel_variance": round(quality.variance, 6),
                    "white_fraction": round(quality.white_fraction, 8),
                    "quality_status": "quarantined" if quality.degraded else "accepted",
                    "quality_reasons": "; ".join(quality.degraded_reasons),
                }
            )
            if quality.degraded:
                degraded_samples.append(sample_id)
        except (OSError, ValueError) as exc:
            invalid_samples.append(sample_id)
            row.update(
                {
                    "quality_status": "quarantined",
                    "quality_reasons": str(exc),
                }
            )
        image_digest = sha256_file(image_path)
        visual_digest = difference_hash(image_path)
        mask_digest = sha256_file(mask_path)
        row["content_sha256"] = image_digest
        row["dhash64"] = visual_digest
        row["mask_sha256"] = mask_digest
        image_hashes.append((sample_id, image_digest))
        visual_hashes.append((sample_id, visual_digest))
        mask_hashes.append((sample_id, mask_digest))
        rows.append(row)

    output_root.mkdir(parents=True, exist_ok=True)
    inventory_path = output_root / "sample_inventory.csv"
    pd.DataFrame(rows).sort_values("sample_id").to_csv(inventory_path, index=False)

    archive_hashes = {
        "images": sha256_file(image_archive),
        "masks": sha256_file(mask_archive),
    }
    revision = f"archive-pair-sha256:{archive_hashes['images']}:{archive_hashes['masks']}"
    timestamp = created_at or datetime.now(timezone.utc)
    receipt = {
        "dataset": "mastr1325",
        "source_revision": revision,
        "license_id": "CC-BY-4.0",
        "authorization_status": "public_data",
        "publisher": "ViCoS Laboratory, University of Ljubljana",
        "source_urls": SOURCE_URLS,
        "archive_sha256": archive_hashes,
        "created_at_utc": timestamp.astimezone(timezone.utc).isoformat(),
        "inventory_sha256": sha256_file(inventory_path),
    }
    receipt_path = output_root / "SOURCE_RECEIPT.json"
    receipt_path.write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n")

    structural_ok = not any(
        (
            missing_masks,
            orphan_masks,
            invalid_samples,
            archive_images != {path.name for path in image_paths},
            archive_masks != {path.name for path in mask_paths},
            set(observed_values) != EXPECTED_MASK_VALUES,
        )
    )
    exact_image_groups = _duplicate_groups(image_hashes)
    identical_dhash_groups = _duplicate_groups(visual_hashes)
    exact_mask_groups = _duplicate_groups(mask_hashes)
    blockers = [
        "publisher_capture_group_metadata_not_available_in_archives",
        "independent_grouped_holdout_not_defined",
        "transfer_checkpoint_revision_and_terms_not_approved",
    ]
    if identical_dhash_groups:
        blockers.append("identical_dhash_groups_require_manual_review")
    report = {
        "dataset": "mastr1325",
        "structural_audit_passed": structural_ok,
        "generalization_training_ready": False,
        "exploratory_use_requires_explicit_authorization": True,
        "counts": {
            "images": len(image_paths),
            "masks": len(mask_paths),
            "paired": len(rows),
            "accepted": sum(row.get("quality_status") == "accepted" for row in rows),
            "degraded": len(degraded_samples),
            "invalid": len(invalid_samples),
        },
        "observed_mask_values": sorted(observed_values),
        "missing_masks": missing_masks,
        "orphan_masks": orphan_masks,
        "invalid_samples": invalid_samples,
        "degraded_samples": degraded_samples,
        "exact_duplicate_image_groups": exact_image_groups,
        "identical_dhash_image_groups": identical_dhash_groups,
        "exact_duplicate_mask_groups": exact_mask_groups,
        "blockers": blockers,
        "outputs": {
            "inventory": inventory_path.name,
            "source_receipt": receipt_path.name,
        },
    }
    report_path = output_root / "DATA_READINESS.json"
    report_path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle-root", type=Path, required=True)
    parser.add_argument("--image-archive", type=Path, required=True)
    parser.add_argument("--mask-archive", type=Path, required=True)
    parser.add_argument("--output-root", type=Path, required=True)
    args = parser.parse_args()
    report = audit_mastr1325(**vars(args))
    print(json.dumps(report, indent=2, sort_keys=True))
    if not report["structural_audit_passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
