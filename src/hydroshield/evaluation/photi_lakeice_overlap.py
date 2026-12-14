"""Screen Photi-LakeIce and MaSTr1325 images for cross-dataset overlap."""

from __future__ import annotations

import argparse
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import tarfile

import numpy as np
from PIL import Image

from hydroshield.data_contract import resolve_dataset_path
from hydroshield.manifest import image_difference_hash, read_manifest, read_verified_manifest_file

from .camera_fingerprints import native_rgb_sha256
from .camera_split_similarity import MAX_HASH_DISTANCE, SPLITS, THUMBNAIL_SIZE
from .photi_lakeice_baselines import (
    ARCHIVE_SHA256,
    PAIR_LIST_SHA256,
    FrameKey,
    verified_archive,
    verified_pairs,
)


@dataclass(frozen=True, slots=True)
class ImageFingerprint:
    size: tuple[int, int]
    pixel_sha256: str
    dhash: int
    thumbnail: np.ndarray


def _fingerprint(data: bytes) -> ImageFingerprint:
    with Image.open(BytesIO(data)) as image:
        rgb = image.convert("RGB")
        thumbnail = rgb.resize(THUMBNAIL_SIZE, Image.Resampling.BILINEAR)
        return ImageFingerprint(
            rgb.size, native_rgb_sha256(rgb), image_difference_hash(rgb), np.asarray(thumbnail, dtype=np.int16),
        )


def _mastr_inventory(manifest: Path) -> tuple[str, dict[str, tuple[str, ImageFingerprint]]]:
    manifest = manifest.resolve()
    contents = manifest.read_bytes()
    rows = read_manifest(BytesIO(contents))
    required = {"dataset", "modality", "sample_id", "split", "file_path", "content_sha256"}
    if (
        not required.issubset(rows.columns) or rows.empty
        or rows["sample_id"].duplicated().any() or rows["sample_id"].eq("").any()
        or not rows["dataset"].eq("mastr1325").all()
        or not rows["modality"].eq("image").all() or not rows["split"].isin(SPLITS).all()
    ):
        raise ValueError("expected MaSTr1325 image rows with unique IDs and known split roles")
    images = {}
    for row in rows.sort_values("sample_id").itertuples(index=False):
        path = resolve_dataset_path(row.file_path, manifest).resolve()
        if not path.is_relative_to(manifest.parent):
            raise ValueError(f"MaSTr1325 image escapes the bundle: {row.sample_id}")
        data = read_verified_manifest_file(path, row.content_sha256)
        images[row.sample_id] = row.split, _fingerprint(data)
    return sha256(contents).hexdigest(), images


def _size_counts(sizes: Iterable[tuple[int, int]]) -> dict[str, int]:
    return {f"{width}x{height}": count for (width, height), count in sorted(Counter(sizes).items())}


def screen(archive: Path, manifest: Path) -> dict:
    manifest_digest, mastr = _mastr_inventory(manifest)
    flagged = []
    photi_sizes: list[tuple[int, int]] = []

    def compare(key: FrameKey, data: bytes) -> None:
        camera, winter, stem = key
        photi = _fingerprint(data)
        photi_sizes.append(photi.size)
        for sample_id, (split, other) in mastr.items():
            exact = photi.pixel_sha256 == other.pixel_sha256
            distance = (photi.dhash ^ other.dhash).bit_count()
            if distance > MAX_HASH_DISTANCE and not exact:
                continue
            flagged.append({
                "photi_camera": camera,
                "photi_winter": winter,
                "photi_frame": stem,
                "mastr_sample_id": sample_id,
                "mastr_split": split,
                "exact_decoded_rgb": exact,
                "dhash_distance": distance,
                "thumbnail_rgb_mae": round(float(np.abs(photi.thumbnail - other.thumbnail).mean()), 4),
            })

    with verified_archive(archive) as source:
        images, _ = verified_pairs(source, visit_image=compare)
    flagged.sort(key=lambda pair: (
        not pair["exact_decoded_rgb"], pair["thumbnail_rgb_mae"], pair["dhash_distance"],
        pair["photi_camera"], pair["photi_winter"], pair["photi_frame"], pair["mastr_sample_id"],
    ))
    return {
        "schema_version": 1,
        "evidence_class": "cross_dataset_image_similarity_screen",
        "mastr_manifest_sha256": manifest_digest,
        "mastr_image_count": len(mastr),
        "mastr_image_counts_by_split": dict(sorted(Counter(split for split, _ in mastr.values()).items())),
        "mastr_native_rgb_sizes": _size_counts(image.size for _, image in mastr.values()),
        "photi_archive_sha256": ARCHIVE_SHA256,
        "photi_fixed_pair_list_sha256": PAIR_LIST_SHA256,
        "photi_image_count": len(images),
        "photi_image_counts_by_camera_winter": dict(sorted(
            Counter(f"{camera}/{winter}" for camera, winter, _ in images).items()
        )),
        "photi_native_rgb_sizes": _size_counts(photi_sizes),
        "image_pairs_compared": len(mastr) * len(images),
        "exact_decoded_rgb_pairs": sum(pair["exact_decoded_rgb"] for pair in flagged),
        "maximum_dhash_distance": MAX_HASH_DISTANCE,
        "candidate_pairs_by_dhash_distance": dict(sorted(
            Counter(pair["dhash_distance"] for pair in flagged).items()
        )),
        "candidate_pair_count": len(flagged),
        "distinct_flagged_mastr_images": len({pair["mastr_sample_id"] for pair in flagged}),
        "distinct_flagged_photi_images": len({
            (pair["photi_camera"], pair["photi_winter"], pair["photi_frame"]) for pair in flagged
        }),
        "thumbnail_rgb_mae_size": THUMBNAIL_SIZE,
        "pairs": flagged,
        "pixel_digest_definition": (
            "SHA-256 of big-endian unsigned 32-bit width and height followed by native RGB bytes "
            "in row-major order. EXIF orientation is not applied."
        ),
        "dhash_definition": (
            "Repository 64-bit difference hash, using adjacent intensities after grayscale "
            "conversion and bilinear reduction to 9 by 8 pixels."
        ),
        "review_order": (
            "Exact decoded matches first, then increasing RGB mean absolute difference "
            "on bilinearly resized review thumbnails, Hamming distance and source IDs."
        ),
        "claim_scope": (
            "Comparison of actual decoded MaSTr1325 manifest images and all verified St. Moritz "
            "fixed-camera images. Similarity flags require visual review. Crops, substantial "
            "transformations, capture provenance and checkpoint pretraining overlap remain open."
        ),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", required=True, type=Path)
    parser.add_argument("--mastr-manifest", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("choose a new output file")
    try:
        report = screen(args.archive, args.mastr_manifest)
        with args.output.open("x", encoding="utf-8") as handle:
            handle.write(json.dumps(report, indent=2) + "\n")
    except (OSError, ValueError, tarfile.TarError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
