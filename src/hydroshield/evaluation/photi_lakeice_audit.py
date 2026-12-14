"""Audit Photi-LakeIce fixed-camera pairs for no-visible-liquid-water support."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import datetime
from hashlib import file_digest, sha256
from io import BytesIO
import json
from pathlib import Path, PurePosixPath
import re
import tarfile

import numpy as np
from PIL import Image


ARCHIVE_SHA256 = "c70608da28487f847bd512ce0eb57cc390bf85cbbe19f89525be9559a06eec95"
FIXED_CAMERAS = {"Cam0", "Cam1"}
PALETTE = {
    "outside_lake": (0, 0, 0, 255),
    "liquid_water": (255, 0, 0, 255),
    "ice": (0, 0, 255, 255),
    "snow": (255, 255, 255, 255),
    "clutter": (0, 255, 0, 255),
}
STEM = re.compile(r"StMoritz_(Cam[01])_(\d{4})[_-](\d{4})[_-](\d{2})[_:](\d{2})")


def _label_counts(image: Image.Image) -> dict[str, int]:
    # The PNG's RGBA bytes are read as one little-endian integer per pixel.
    pixels = np.frombuffer(image.convert("RGBA").tobytes(), dtype="<u4")
    counts = {
        name: int(np.count_nonzero(pixels == int.from_bytes(bytes(rgba), "little")))
        for name, rgba in PALETTE.items()
    }
    counts["outside_palette"] = int(pixels.size - sum(counts.values()))
    return counts


def _stamp(stem: str, camera: str) -> datetime | None:
    match = STEM.fullmatch(stem)
    if match is None or match[1] != camera:
        return None
    try:
        return datetime.strptime("".join(match.groups()[1:]), "%Y%m%d%H%M")
    except ValueError:
        return None


def audit(source: Path) -> dict:
    listing: Counter[str] = Counter()
    frames: dict[tuple[str, str], dict[str, tuple]] = defaultdict(dict)
    labels: dict[tuple[str, str], dict[str, tuple]] = defaultdict(dict)
    all_paths: set[str] = set()
    readme = b""
    with source.open("rb") as stream:
        digest = file_digest(stream, "sha256").hexdigest()
        if digest != ARCHIVE_SHA256:
            raise ValueError("archive SHA-256 differs from the audited ETH download")
        stream.seek(0)
        with tarfile.open(fileobj=stream, mode="r|xz") as archive:
            for entry in archive:
                if not entry.isfile():
                    continue
                path = PurePosixPath(entry.name)
                if path.is_absolute() or ".." in path.parts or entry.name in all_paths:
                    raise ValueError(f"unexpected archive member path: {entry.name}")
                all_paths.add(entry.name)
                if entry.name == "Dataset/readme.txt":
                    readme = archive.extractfile(entry).read()
                    continue
                if len(path.parts) != 6:
                    continue
                _, lake, winter, camera, role, _ = path.parts
                if role not in {"Data", "Labels"} or path.suffix.lower() not in {".jpg", ".jpeg", ".png"}:
                    continue
                listing[f"{lake}/{winter}/{camera}/{role}"] += 1
                if lake != "StMoritz" or camera not in FIXED_CAMERAS:
                    continue
                group = (camera, winter)
                entries = frames[group] if role == "Data" else labels[group]
                if path.stem in entries:
                    raise ValueError(f"duplicate frame or mask stem: {entry.name}")
                data = archive.extractfile(entry).read()
                with Image.open(BytesIO(data)) as image:
                    image.load()
                    counts = _label_counts(image) if role == "Labels" and image.mode in {"RGB", "RGBA"} else None
                    entries[path.stem] = (image.size, sha256(data).hexdigest(), image.mode, counts)

    if not readme or not frames or frames.keys() != labels.keys():
        raise ValueError("research use notice or fixed-camera folders are missing")
    summaries = []
    pairs = sha256()
    for group, images in sorted(frames.items()):
        masks = labels[group]
        camera, winter = group
        stats: Counter[str] = Counter({
            "unpaired_images": len(images.keys() - masks.keys()),
            "unpaired_masks": len(masks.keys() - images.keys()),
        })
        modes: Counter[str] = Counter()
        dates: set[str] = set()
        negative_dates: set[str] = set()
        sizes: set[tuple[int, int]] = set()
        for stem in sorted(images.keys() & masks.keys()):
            size, image_digest, _, _ = images[stem]
            label_size, label_digest, label_mode, counts = masks[stem]
            modes[label_mode] += 1
            if size != label_size:
                raise ValueError(f"image and mask sizes differ: {stem}")
            sizes.add(size)
            when = _stamp(stem, camera)
            stamp = when.date().isoformat() if when is not None else None
            if stamp:
                dates.add(stamp)
            else:
                stats["capture_date_unparsed"] += 1
            pairs.update(f"{camera},{winter},{stem},{image_digest},{label_digest}\n".encode("ascii"))
            stats["pairs"] += 1
            if counts is None:
                stats["non_rgb_masks"] += 1
                continue
            if counts["outside_palette"]:
                stats["frames_with_unmapped_rgba"] += 1
                continue
            if counts["liquid_water"]:
                stats["liquid_water_present"] += 1
            elif counts["ice"] + counts["snow"]:
                stats["no_liquid_water_with_ice_or_snow"] += 1
                if stamp:
                    negative_dates.add(stamp)
            else:
                stats["no_scored_lake_surface"] += 1
        summaries.append({
            "camera": camera,
            "winter": winter,
            "resolutions_wh": sorted(sizes),
            "first_capture_date": min(dates, default=None),
            "last_capture_date": max(dates, default=None),
            "mask_modes": dict(modes),
            "capture_days": len(dates),
            "dates_with_zero_liquid_water_labels": sorted(negative_dates),
            **{key: stats[key] for key in (
                "pairs", "unpaired_images", "unpaired_masks", "capture_date_unparsed",
                "non_rgb_masks", "frames_with_unmapped_rgba", "liquid_water_present",
                "no_liquid_water_with_ice_or_snow", "no_scored_lake_surface",
            )},
        })

    return {
        "schema_version": 1,
        "scope": "fixed_alpine_webcam_label_inventory",
        "publisher": "ETH Zurich Photogrammetry and Remote Sensing Group",
        "dataset": "Photi-LakeIce",
        "research_release": "noncommercial research use per the archive README",
        "archive_url": "https://share.phys.ethz.ch/~pf/tommdata/Dataset.tar.xz",
        "dataset_page": "https://github.com/prs-eth/photi-lakeice-dataset",
        "palette_source": "https://isprs-annals.copernicus.org/articles/V-2-2020/549/2020/",
        "archive_size_bytes": source.stat().st_size,
        "archive_sha256": digest,
        "readme_sha256": sha256(readme).hexdigest(),
        "fixed_pair_list_sha256": pairs.hexdigest(),
        "fixed_pair_list_definition": (
            "SHA-256 of ASCII CSV lines in camera, winter and stem order. "
            "Each line holds camera, winter, stem, original frame SHA-256 and original label SHA-256."
        ),
        "palette_rgba": PALETTE,
        "strict_negative_rule": (
            "Exact palette across a native RGB/RGBA label grid. At least one ice or snow pixel."
            " Zero liquid water pixels. Outside-lake and clutter pixels are unscored."
        ),
        "archive_group_file_counts": dict(sorted(listing.items())),
        "fixed_st_moritz_camera_winters": summaries,
        "claim_scope": (
            "Liquid-water absence in annotated lake regions with ice or snow. "
            "Sihl camera rotates and is outside the fixed-camera label audit. "
            "Training overlap, model scores, field-site dry scenes and capture independence are open."
        ),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("choose a new output file")
    try:
        report = audit(args.archive)
        with args.output.open("x", encoding="utf-8") as stream:
            stream.write(json.dumps(report, indent=2) + "\n")
    except (OSError, ValueError, tarfile.TarError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
