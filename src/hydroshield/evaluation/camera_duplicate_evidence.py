"""Compare the original RGB and mask pixels for each MaSTr duplicate-review group."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
from itertools import combinations
import json
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

from hydroshield.data_contract import DataContract, MaskMapping, resolve_dataset_path
from hydroshield.duplicate_review import _load_review_records, build_duplicate_review_template
from hydroshield.manifest import (
    image_difference_hash,
    load_binary_mask,
    read_manifest,
    read_verified_manifest_file,
)
from hydroshield.reviewed_bundle import sha256_file


@dataclass(frozen=True)
class Frame:
    sample_id: str
    content_sha256: str
    rgb: np.ndarray
    mask: np.ndarray


def _verified_bytes(manifest: Path, relative: str, digest: str) -> BytesIO:
    path = resolve_dataset_path(relative, manifest).resolve()
    if not path.is_relative_to(manifest.parent):
        raise ValueError(f"sample path escapes the frozen manifest directory: {relative}")
    return BytesIO(read_verified_manifest_file(path, digest))


def _read_frame(
    manifest: Path, row: Any, review: dict[str, str], group_id: str, mapping: MaskMapping,
) -> Frame:
    sample_id = review["sample_id"]
    if (
        row["dataset"] != "mastr1325" or row["group_id"] != f"similarity:{group_id}"
        or row["file_path"] != review["file_path"] or row["mask_path"] != review["mask_path"]
    ):
        raise ValueError(f"review row does not match its frozen manifest row: {sample_id}")
    return read_native_frame(manifest, sample_id, row, mapping, expected_dhash=review["dhash64"])


def read_native_frame(
    manifest: Path, sample_id: str, row: Any, mapping: MaskMapping,
    *, expected_dhash: str | None = None,
) -> Frame:
    """Read and verify the original image and mapped mask in the same grid."""
    image_bytes = _verified_bytes(manifest, row["file_path"], row["content_sha256"])
    with Image.open(image_bytes) as image:
        if expected_dhash is not None and f"{image_difference_hash(image):016x}" != expected_dhash:
            raise ValueError(f"review image dHash does not match its row: {sample_id}")
        rgb = np.asarray(image.convert("RGB"), dtype=np.int16)
    mask_bytes = _verified_bytes(manifest, row["mask_path"], row["mask_sha256"])
    mask = load_binary_mask(mask_bytes, mapping)
    if rgb.shape[:2] != mask.shape:
        raise ValueError(f"image and mask grids differ: {sample_id}")
    return Frame(sample_id, row["content_sha256"], rgb, mask)


def compare_native_frames(left: Frame, right: Frame, ignore: int) -> dict[str, Any]:
    if left.rgb.shape != right.rgb.shape:
        raise ValueError(f"native grids differ in pair {left.sample_id}, {right.sample_id}")
    differences = np.abs(left.rgb - right.rgb)
    changed_pixels = int(np.count_nonzero(np.any(differences, axis=2)))
    jointly_valid = (left.mask != ignore) & (right.mask != ignore)
    common_pixels = int(np.count_nonzero(jointly_valid))
    changed_labels = int(np.count_nonzero(jointly_valid & (left.mask != right.mask)))
    return {
        "sample_ids": [left.sample_id, right.sample_id],
        "same_rgb_file_sha256": left.content_sha256 == right.content_sha256,
        "rgb_pixels_changed": changed_pixels,
        "rgb_mean_absolute_difference": round(float(differences.mean()), 6),
        "mapped_masks_equal": bool(np.array_equal(left.mask, right.mask)),
        "jointly_valid_pixels": common_pixels,
        "water_label_pixels_changed": changed_labels,
        "water_label_disagreement_fraction": changed_labels / common_pixels if common_pixels else None,
    }


def analyze_review(
    manifest_path: Path, review_csv: Path, summary: Path, contract_path: Path,
) -> dict[str, Any]:
    manifest_path = manifest_path.resolve()
    manifest_data = manifest_path.read_bytes()
    contract_sha = sha256_file(contract_path)
    mapping = DataContract.from_yaml(contract_path).mask_mappings["mastr1325"]
    roster = build_duplicate_review_template(review_csv=review_csv, summary_path=summary)
    review_groups = _load_review_records(review_csv)
    references = {
        item["group_id"]: item for item in roster["contact_sheets"]
    }
    images = read_manifest(BytesIO(manifest_data)).loc[lambda rows: rows["modality"].eq("image")]
    index = images.set_index("sample_id", verify_integrity=True)
    groups = []
    for group_id, review_rows in review_groups.items():
        if len(review_rows) < 2 or len({row["dhash64"] for row in review_rows}) != 1:
            raise ValueError(f"expected a group of at least two frames with one dHash: {group_id}")
        frames = [
            _read_frame(manifest_path, index.loc[row["sample_id"]], row, group_id, mapping)
            for row in review_rows
        ]
        sample_ids = [frame.sample_id for frame in frames]
        split = index.loc[sample_ids, "split"].unique().tolist()
        if len(split) != 1:
            raise ValueError(f"review group crosses frozen splits: {group_id}")
        pairs = [
            compare_native_frames(left, right, mapping.output_ignore_value)
            for left, right in combinations(frames, 2)
        ]
        pairs.sort(key=lambda item: (item["rgb_mean_absolute_difference"], item["sample_ids"]))
        groups.append({
            "group_id": group_id,
            "split": split[0],
            "dhash64": review_rows[0]["dhash64"],
            "sample_ids": sample_ids,
            "contact_sheet": references[group_id],
            "pairs": pairs,
        })

    for path, expected in (
        (manifest_path, sha256(manifest_data).hexdigest()),
        (contract_path, contract_sha),
        (review_csv, roster["source_review_csv_sha256"]),
        (summary, roster["source_summary_sha256"]),
    ):
        if sha256_file(path) != expected:
            raise ValueError(f"audit input bytes changed while comparing frames: {path.name}")
    pairs = [pair for group in groups for pair in group["pairs"]]
    return {
        "schema_version": 1,
        "evidence_scope": "same_dhash_group_pixel_comparison",
        "source_manifest_sha256": sha256(manifest_data).hexdigest(),
        "data_contract_sha256": contract_sha,
        "review_csv_sha256": roster["source_review_csv_sha256"],
        "review_summary_sha256": roster["source_summary_sha256"],
        "group_count": len(groups),
        "sample_count": sum(len(group["sample_ids"]) for group in groups),
        "pair_count": len(pairs),
        "same_rgb_file_pairs": sum(pair["same_rgb_file_sha256"] for pair in pairs),
        "same_decoded_rgb_pairs": sum(pair["rgb_pixels_changed"] == 0 for pair in pairs),
        "same_mapped_mask_pairs": sum(pair["mapped_masks_equal"] for pair in pairs),
        "method": (
            "Compare corresponding native pixels with no alignment or resize. "
            "Compare mapped water/background only where both masks are valid. "
            "An equal mask or small RGB gap does not establish capture identity or justify an exclusion."
        ),
        "groups": groups,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--review-csv", type=Path, required=True)
    parser.add_argument("--summary", type=Path, required=True)
    parser.add_argument("--contract", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("choose a new output file")
    try:
        report = analyze_review(args.manifest, args.review_csv, args.summary, args.contract)
        with args.output.open("x", encoding="utf-8") as handle:
            handle.write(json.dumps(report, indent=2, allow_nan=False) + "\n")
    except (KeyError, OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
