"""Measure nearest-neighbor label geometry on the MaSTr1325 training role."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import cv2
import numpy as np

from backend.app.vision.preprocess import letterbox_mask, letterbox_transform
from hydroshield.data_contract import DataContract, resolve_dataset_path, validate_manifest_frame
from hydroshield.evaluation.metrics import boundary_metrics
from hydroshield.manifest import (
    load_binary_mask,
    manifest_asset_scope_issues,
    read_manifest,
    read_verified_manifest_file,
)


MASTR_PRE_REVIEW_MANIFEST_SHA256 = "a77e4609a87fcfdbff6fa1b614ac2c11f93e3bdb997029da941ecf8b0c7a4e97"
PIXEL_TOTALS = (
    "native_valid_pixels",
    "native_water_pixels",
    "changed_native_valid_pixels",
    "native_valid_restored_as_ignore",
    "native_ignore_restored_as_valid",
    "native_water_lost",
    "native_background_restored_as_water",
)


def _undefined_boundary_reason(
    native: np.ndarray, valid: np.ndarray, *, water_pixels: int, valid_pixels: int,
) -> str:
    if not valid_pixels:
        return "all_pixels_ignored"
    if not water_pixels:
        return "valid_background_only"
    if water_pixels == valid_pixels:
        return "valid_water_only"
    valid_horizontal = valid[:, :-1] & valid[:, 1:]
    valid_vertical = valid[:-1, :] & valid[1:, :]
    if (
        np.any(valid_horizontal & (native[:, :-1] != native[:, 1:]))
        or np.any(valid_vertical & (native[:-1, :] != native[1:, :]))
    ):
        # The project metric removes interfaces on the outside image border.
        return "valid_transitions_only_on_excluded_image_border"
    return "water_and_background_separated_by_ignored_pixels"


def _measure_mask(
    native: np.ndarray, *, image_size: int, ignore_value: int, tolerance: int,
) -> dict[str, Any]:
    transform = letterbox_transform(native.shape, image_size)
    canvas = letterbox_mask(native, transform, ignore_value=ignore_value)
    content = canvas[
        transform.pad_top : transform.pad_top + transform.resized_height,
        transform.pad_left : transform.pad_left + transform.resized_width,
    ]
    restored = cv2.resize(
        content, (transform.original_width, transform.original_height), interpolation=cv2.INTER_NEAREST,
    )
    original_valid = native != ignore_value
    restored_ignore = restored == ignore_value
    restored_water = restored == 1
    original_water = native == 1
    boundary = boundary_metrics(
        native, restored_water, tolerance=tolerance, ignore_value=ignore_value,
    )
    valid_pixels = int(np.count_nonzero(original_valid))
    water_pixels = int(np.count_nonzero(original_water))
    undefined_reason = (
        _undefined_boundary_reason(native, original_valid, water_pixels=water_pixels, valid_pixels=valid_pixels)
        if boundary["boundary_f1"] is None else None
    )
    return {
        "native_width_height": [transform.original_width, transform.original_height],
        "canvas_content_width_height": [transform.resized_width, transform.resized_height],
        "native_valid_pixels": valid_pixels,
        "native_water_pixels": water_pixels,
        "changed_native_valid_pixels": int(np.count_nonzero(original_valid & (native != restored))),
        "native_valid_restored_as_ignore": int(np.count_nonzero(original_valid & restored_ignore)),
        "native_ignore_restored_as_valid": int(np.count_nonzero(~original_valid & ~restored_ignore)),
        "native_water_lost": int(np.count_nonzero(original_water & ~restored_water)),
        "native_background_restored_as_water": int(np.count_nonzero((native == 0) & restored_water)),
        "native_boundary_f1": boundary["boundary_f1"],
        "native_boundary_undefined_reason": undefined_reason,
    }


def _summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    totals = {name: sum(row[name] for row in rows) for name in PIXEL_TOTALS}
    boundaries = [row["native_boundary_f1"] for row in rows if row["native_boundary_f1"] is not None]
    undefined_reasons = Counter(
        row["native_boundary_undefined_reason"]
        for row in rows if row["native_boundary_undefined_reason"] is not None
    )
    valid = totals["native_valid_pixels"]
    return {
        "masks": len(rows),
        **totals,
        "changed_native_valid_pixel_fraction": totals["changed_native_valid_pixels"] / valid if valid else None,
        "native_boundary_f1_mean": float(np.mean(boundaries)) if boundaries else None,
        "native_boundary_f1_minimum": min(boundaries) if boundaries else None,
        "native_boundary_f1_defined_masks": len(boundaries),
        "native_boundary_f1_undefined_masks": len(rows) - len(boundaries),
        "native_boundary_f1_undefined_reasons": dict(sorted(undefined_reasons.items())),
    }


def audit_training_masks(
    manifest_path: Path,
    contract_path: Path,
    *,
    expected_manifest_sha256: str = MASTR_PRE_REVIEW_MANIFEST_SHA256,
    image_size: int = 512,
    boundary_tolerance: int = 3,
) -> dict[str, Any]:
    """Use only verified masks from the manifest's existing train role."""
    if image_size < 1 or boundary_tolerance < 0:
        raise ValueError("image size must be positive and boundary tolerance nonnegative")
    manifest_bytes = read_verified_manifest_file(manifest_path, expected_manifest_sha256)
    frame = read_manifest(BytesIO(manifest_bytes))
    contract_bytes = contract_path.read_bytes()
    with TemporaryDirectory(prefix="hydroshield-mask-geometry-") as directory:
        snapshot = Path(directory) / "contract.yaml"
        snapshot.write_bytes(contract_bytes)
        contract = DataContract.from_yaml(snapshot)
    metadata = validate_manifest_frame(frame, contract)
    if not metadata.ok:
        raise ValueError(f"manifest metadata failed: {metadata.to_dict()}")
    scope = manifest_asset_scope_issues(frame, manifest_path, asset_splits={"train"})
    if scope:
        raise ValueError(f"training asset scope failed: {scope[0].message}")
    train = frame.loc[frame["split"].eq("train") & frame["modality"].eq("image")]
    if train.empty or set(train["dataset"]) != {"mastr1325"}:
        raise ValueError("this audit requires MaSTr1325 training-role masks")
    authority = set(train["authorization_status"])
    if authority not in ({"public_data"}, {"synthetic_fixture"}):
        raise ValueError("this audit requires public MaSTr1325 data or an explicit synthetic fixture")

    mapping = contract.mask_mappings["mastr1325"]
    rows = []
    by_group = defaultdict(list)
    for row in train.sort_values("sample_id").itertuples(index=False):
        mask_path = resolve_dataset_path(row.mask_path, manifest_path)
        mask_bytes = read_verified_manifest_file(mask_path, row.mask_sha256)
        native = load_binary_mask(BytesIO(mask_bytes), mapping)
        result = {
            "sample_id": row.sample_id,
            "group_id": row.group_id,
            **_measure_mask(
                native, image_size=image_size, ignore_value=mapping.output_ignore_value,
                tolerance=boundary_tolerance,
            ),
        }
        rows.append(result)
        by_group[row.group_id].append(result)

    return {
        "schema_version": 1,
        "evidence_class": "public_dataset_mask_geometry" if authority == {"public_data"} else "synthetic_fixture",
        "scope": "MaSTr1325 training-role labels and nearest-neighbor geometry",
        "manifest_sha256": sha256(manifest_bytes).hexdigest(),
        "data_contract_sha256": sha256(contract_bytes).hexdigest(),
        "image_size": image_size,
        "native_boundary_tolerance_pixels": boundary_tolerance,
        "mask_interpolation": "nearest_neighbor",
        "boundary_valid_support": "original valid labels; restored ignore supplies no positive water prediction",
        "mask_reads_by_split": {"train": len(rows), "calibration": 0, "test": 0},
        "rgb_image_reads": 0,
        "model_fitting_performed": False,
        "training_permitted": False,
        "duplicate_review_status": (
            "PENDING_HUMAN_REVIEW" if expected_manifest_sha256 == MASTR_PRE_REVIEW_MANIFEST_SHA256 else "UNAFFECTED"
        ),
        "summary": _summarize(rows),
        "groups": {group: _summarize(by_group[group]) for group in sorted(by_group)},
        "samples": rows,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--contract", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--manifest-sha256", default=MASTR_PRE_REVIEW_MANIFEST_SHA256)
    parser.add_argument("--image-size", type=int, default=512)
    parser.add_argument("--boundary-tolerance", type=int, default=3)
    args = parser.parse_args()
    try:
        if args.output.exists():
            raise FileExistsError(f"output already exists: {args.output}")
        report = audit_training_masks(
            args.manifest, args.contract, expected_manifest_sha256=args.manifest_sha256,
            image_size=args.image_size, boundary_tolerance=args.boundary_tolerance,
        )
        with args.output.open("x", encoding="utf-8") as output:
            json.dump(report, output, indent=2, allow_nan=False)
            output.write("\n")
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(f"Wrote {report['summary']['masks']} verified training-mask geometry records to {args.output}")


if __name__ == "__main__":
    main()
