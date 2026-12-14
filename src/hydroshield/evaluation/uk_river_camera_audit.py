"""Verify the published four-site UK river camera labels and pairing."""

from __future__ import annotations

import argparse
from collections import Counter
from contextlib import contextmanager
from hashlib import file_digest, sha256
from io import BytesIO
from pathlib import Path, PurePosixPath
from tempfile import TemporaryFile
from zipfile import BadZipFile, ZipFile

import numpy as np
from PIL import Image

from hydroshield.cli.replay_intake import write_receipt


DOI = "10.5281/zenodo.18758987"
SIZE = 316304870
ARCHIVE_MD5 = "2c0b02412e99521518f8624c1f77a929"
DIRECTORY_OFFSET = 316109613
DIRECTORY_SIZE = 195235
DIRECTORY_SHA256 = "41f784000be3757580932c125563471ad540ee3d659fa52de8dbb689b3a7a7b8"
SITE_COUNTS = {"DiglisLock": 141, "Evesham": 136, "Strensham": 144, "Tewkesbury": 138}
MASK_RANGES = {
    "diglis-lock.part": (343, 1290349),
    "evesham.part": (59609441, 60624535),
    "strensham.part": (130538344, 131397336),
    "tewkesbury.part": (236135779, 236892142),
}
WATER_PALETTE = [0, 0, 0, 128, 0, 0]


@contextmanager
def _mask_archive(directory: Path):
    catalog = (directory / "central-directory.bin").read_bytes()
    if (
        len(catalog) != SIZE - DIRECTORY_OFFSET
        or sha256(catalog[:DIRECTORY_SIZE]).hexdigest() != DIRECTORY_SHA256
    ):
        raise ValueError("ZIP directory differs from the pinned publisher inventory")
    # The sparse view contains the ZIP directory and annotation members only.
    with TemporaryFile() as source:
        for name, (start, end) in MASK_RANGES.items():
            payload = (directory / name).read_bytes()
            if len(payload) != end - start:
                raise ValueError(f"incomplete annotation byte range: {name}")
            source.seek(start)
            source.write(payload)
        source.seek(DIRECTORY_OFFSET)
        source.write(catalog)
        with ZipFile(source) as archive:
            yield archive


@contextmanager
def _full_archive(path: Path):
    if path.stat().st_size != SIZE:
        raise ValueError("archive byte count differs from the publisher record")
    with path.open("rb") as source:
        if file_digest(source, "md5").hexdigest() != ARCHIVE_MD5:
            raise ValueError("archive checksum differs from the publisher record")
        source.seek(0)
        digest = file_digest(source, "sha256").hexdigest()
        source.seek(0)
        with ZipFile(source) as archive:
            yield archive, digest


def _paired_members(archive: ZipFile) -> dict[str, dict[str, tuple[str, str]]]:
    files = archive.namelist()
    names = set(files)
    if len(files) != len(names):
        raise ValueError("ZIP directory contains repeated entries")

    sites = {}
    for site, count in SITE_COUNTS.items():
        root = f"dataset/{site}"
        images = {
            PurePosixPath(name).stem: name for name in names
            if PurePosixPath(name).parent.as_posix() == f"{root}/Images/water" and name.endswith(".jpg")
        }
        masks = {
            PurePosixPath(name).stem: name for name in names
            if PurePosixPath(name).parent.as_posix() == f"{root}/Annotations/water" and name.endswith(".png")
        }
        if images.keys() != masks.keys() or len(images) != count:
            raise ValueError(f"publisher image and water-mask names do not form {count} pairs for {site}")
        sites[site] = {frame: (images[frame], masks[frame]) for frame in sorted(images)}
    return sites


def _measure_mask(payload: bytes) -> tuple[tuple[int, int], int]:
    with Image.open(BytesIO(payload)) as mask:
        if mask.format != "PNG" or mask.mode != "P" or mask.getpalette()[:6] != WATER_PALETTE:
            raise ValueError("unexpected UK camera water-mask palette")
        values = np.asarray(mask)
        if values.ndim != 2 or not values.size or int(values.max()) > 1:
            raise ValueError("UK camera water-mask indices must be 0 for background and 1 for water")
        return mask.size, int(np.count_nonzero(values))


def _inspect_image(payload: bytes, dimensions: tuple[int, int]) -> str:
    with Image.open(BytesIO(payload)) as image:
        if image.format != "JPEG" or image.mode != "RGB" or image.size != dimensions:
            raise ValueError("UK camera image and mask must agree on the raw RGB geometry")
        if image.getexif().get(274, 1) != 1:
            raise ValueError("unexpected EXIF orientation for UK camera image")
        return sha256(image.tobytes()).hexdigest()


def _audit(archive: ZipFile, *, full_archive_sha256: str | None) -> dict:
    sites = {}
    pairs = []
    image_groups: dict[str, set[str]] = {}
    for site, roster in _paired_members(archive).items():
        dimensions = Counter()
        label_hashes = Counter()
        numerator = denominator = dry = 0
        for frame, (image_member, mask_member) in roster.items():
            mask_bytes = archive.read(mask_member)
            mask_size, water = _measure_mask(mask_bytes)
            pixels = mask_size[0] * mask_size[1]
            label_hash = sha256(mask_bytes).hexdigest()
            label_hashes[label_hash] += 1
            dimensions[f"{mask_size[0]}x{mask_size[1]}"] += 1
            numerator += water
            denominator += pixels
            dry += int(water == 0)
            image_hash = None
            if full_archive_sha256 is not None:
                image_hash = _inspect_image(archive.read(image_member), mask_size)
                image_groups.setdefault(image_hash, set()).add(site)
            pairs.append({
                "site": site,
                "frame_id": frame,
                "image_member": image_member,
                "mask_member": mask_member,
                "mask_size_width_height": list(mask_size),
                "water_pixels": water,
                "total_pixels": pixels,
                "mask_sha256": label_hash,
                "decoded_rgb_sha256": image_hash,
            })
        sites[site] = {
            "matched_names": len(roster),
            "decoded_masks": len(roster),
            "decoded_images": len(roster) if full_archive_sha256 is not None else 0,
            "mask_dimensions": dict(sorted(dimensions.items())),
            "dry_masks": dry,
            "pooled_water_fraction": numerator / denominator,
            "repeated_identical_mask_members": len(roster) - len(label_hashes),
        }
    return {
        "schema_version": 1,
        "evidence_class": (
            "FULL_PUBLISHER_ARCHIVE_DATA_AUDIT" if full_archive_sha256 is not None
            else "PUBLISHER_ZIP_INVENTORY_AND_WATER_MASK_RANGE_AUDIT"
        ),
        "publisher_doi": DOI,
        "publisher_license": "CC BY 4.0",
        "published_archive_size_bytes": SIZE,
        "published_archive_md5": ARCHIVE_MD5,
        "verified_full_archive_sha256": full_archive_sha256,
        "publisher_zip_directory_sha256": DIRECTORY_SHA256,
        "capture_period": {"first_date": "2012-11-21", "last_date": "2012-12-05", "event_count": 1},
        "label_index": {"0": "background", "1": "water"},
        "water_display_rgb": WATER_PALETTE[3:],
        "sites": sites,
        "decoded_cross_site_image_digest_groups": (
            sum(len(s) > 1 for s in image_groups.values()) if full_archive_sha256 is not None else None
        ),
        "manifest": pairs,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument("--archive", type=Path, help="complete publisher ZIP")
    inputs.add_argument("--mask-ranges", type=Path, help="published annotation ranges and ZIP directory")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists() or args.output.is_symlink():
        parser.error("choose a new output path")
    try:
        if args.archive:
            with _full_archive(args.archive) as (archive, archive_digest):
                report = _audit(archive, full_archive_sha256=archive_digest)
        else:
            with _mask_archive(args.mask_ranges) as archive:
                report = _audit(archive, full_archive_sha256=None)
        write_receipt(args.output, report)
    except (BadZipFile, OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
