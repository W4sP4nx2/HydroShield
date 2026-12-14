"""Score HydroShield's fixed mask rules on the audited St. Moritz camera pairs."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from hashlib import file_digest, sha256
from io import BytesIO
import json
from pathlib import Path, PurePosixPath
import tarfile
from typing import BinaryIO

import numpy as np
from PIL import Image

from .fixed_water_masks import FIXED_WATER_MASK_RULES, fixed_water_masks
from .metrics import confusion_counts, metrics_from_counts
from .photi_lakeice_audit import ARCHIVE_SHA256, FIXED_CAMERAS, PALETTE


PAIR_LIST_SHA256 = "3046a8b0ee6df2706caa4d992e0798708b35dfbebdf04a0bfb01bcd3b6bd7fbb"
IGNORE = 255
FRAME_COUNTS = (
    "pairs", "liquid_water_present", "no_liquid_water_with_ice_or_snow",
    "non_rgb_masks", "frames_with_unmapped_rgba", "no_scored_lake_surface",
)
FrameKey = tuple[str, str, str]


def _fixed_members(
    archive: tarfile.TarFile, wanted_role: str | None = None,
) -> Iterator[tuple[FrameKey, str, bytes]]:
    seen: set[tuple[FrameKey, str]] = set()
    for entry in archive:
        path = PurePosixPath(entry.name)
        if not entry.isfile() or len(path.parts) != 6:
            continue
        root, lake, winter, camera, role, _ = path.parts
        if (root, lake) != ("Dataset", "StMoritz") or camera not in FIXED_CAMERAS:
            continue
        if role not in {"Data", "Labels"} or (wanted_role is not None and role != wanted_role):
            continue
        if path.suffix.lower() not in {".jpg", ".jpeg", ".png"}:
            continue
        key = camera, winter, path.stem
        if (key, role) in seen:
            raise ValueError(f"duplicate {role} stem: {entry.name}")
        seen.add((key, role))
        with archive.extractfile(entry) as stream:
            yield key, role, stream.read()


def _water_mask(label: Image.Image) -> tuple[np.ndarray | None, str]:
    if label.mode not in {"RGB", "RGBA"}:
        return None, "non_rgb_masks"
    rgba = np.frombuffer(label.convert("RGBA").tobytes(), dtype="<u4")
    mask = np.full(rgba.shape, IGNORE, dtype=np.uint8)
    recognized = np.zeros(rgba.shape, dtype=bool)
    for name, color in PALETTE.items():
        matches = rgba == int.from_bytes(bytes(color), "little")
        recognized |= matches
        if name == "liquid_water":
            mask[matches] = 1
        elif name in {"ice", "snow"}:
            mask[matches] = 0
    if not recognized.all():
        return None, "frames_with_unmapped_rgba"
    if np.any(mask == 1):
        return mask.reshape(label.height, label.width), "liquid_water_present"
    if np.any(mask == 0):
        return mask.reshape(label.height, label.width), "no_liquid_water_with_ice_or_snow"
    return None, "no_scored_lake_surface"


def _empty_rule_counts(include_model: bool = False) -> dict[str, Counter[str]]:
    counts = {name: Counter() for name in FIXED_WATER_MASK_RULES}
    if include_model:
        counts["model"] = Counter()
    return counts


def _score_frame(
    rgb: np.ndarray, truth: np.ndarray, dry: bool, rules: dict[str, Counter[str]],
    model_mask: np.ndarray | None = None,
    *, extra_predictions: Mapping[str, np.ndarray] | None = None,
) -> dict[str, np.ndarray]:
    predictions = dict(fixed_water_masks(rgb))
    if model_mask is not None:
        predictions["model"] = model_mask
    if extra_predictions:
        predictions.update(extra_predictions)
    for name, prediction in predictions.items():
        result = confusion_counts(truth, prediction, ignore_value=IGNORE)
        counts = rules[name]
        counts.update(result)
        if dry:
            counts["dry_frames"] += 1
            counts["dry_false_positive_frames"] += int(result["false_positive"] > 0)
            counts["dry_false_positive_pixels"] += result["false_positive"]
            counts["dry_valid_pixels"] += result["valid_pixels"]
    return predictions


def _summary(frames: Counter[str], rules: dict[str, Counter[str]]) -> dict:
    results = {}
    for name, counts in rules.items():
        overlap = metrics_from_counts(counts)
        results[name] = {
            "water_iou": overlap["water_iou"],
            "water_recall": overlap["water_recall"],
            **{key: counts[key] for key in (
                "true_positive", "true_negative", "false_positive", "false_negative",
                "valid_pixels", "dry_frames", "dry_false_positive_frames",
                "dry_false_positive_pixels", "dry_valid_pixels",
            )},
            "dry_scene_false_positive_rate": (
                counts["dry_false_positive_frames"] / counts["dry_frames"]
                if counts["dry_frames"] else None
            ),
            "dry_pixel_false_positive_rate": (
                counts["dry_false_positive_pixels"] / counts["dry_valid_pixels"]
                if counts["dry_valid_pixels"] else None
            ),
        }
    return {
        **{key: frames[key] for key in FRAME_COUNTS},
        "scored_frames": frames["liquid_water_present"] + frames["no_liquid_water_with_ice_or_snow"],
        "rules": results,
    }


@contextmanager
def verified_archive(source: Path) -> Iterator[BinaryIO]:
    with source.open("rb") as stream:
        if file_digest(stream, "sha256").hexdigest() != ARCHIVE_SHA256:
            raise ValueError("archive SHA-256 differs from the audited ETH download")
        stream.seek(0)
        yield stream


def verified_pairs(
    stream: BinaryIO, *, visit_image: Callable[[FrameKey, bytes], None] | None = None,
) -> tuple[dict[FrameKey, str], dict[FrameKey, bytes]]:
    """Check pairing and let an optional read-only visitor see each image in the same pass."""
    images, labels = {}, {}
    # Store compressed labels and the image digests, keeping full images off disk.
    with tarfile.open(fileobj=stream, mode="r|xz") as archive:
        for key, role, data in _fixed_members(archive):
            if role == "Data":
                images[key] = sha256(data).hexdigest()
                if visit_image is not None:
                    visit_image(key, data)
            else:
                labels[key] = data
    if images.keys() != labels.keys():
        raise ValueError("fixed-camera frames and labels are not paired one to one")

    pair_list = sha256()
    for key, image_digest in sorted(images.items()):
        label_digest = sha256(labels[key]).hexdigest()
        pair_list.update((",".join((*key, image_digest, label_digest)) + "\n").encode("ascii"))
    if pair_list.hexdigest() != PAIR_LIST_SHA256:
        raise ValueError("pair list SHA-256 differs from the audited fixed-camera inventory")
    return images, labels


def score_pairs(
    stream: BinaryIO,
    images: dict[FrameKey, str],
    labels: dict[FrameKey, bytes],
    predict: Callable[[bytes], np.ndarray] | None = None,
    *,
    additional_models: Mapping[str, Callable[[bytes], np.ndarray]] | None = None,
    observe: Callable[[FrameKey, np.ndarray, dict[str, np.ndarray]], None] | None = None,
) -> dict:
    additional_models = dict(additional_models or {})
    if additional_models.keys() & (FIXED_WATER_MASK_RULES.keys() | {"model"}):
        raise ValueError("additional model names must differ from the fixed rules and legacy model name")

    def new_rule_counts() -> dict[str, Counter[str]]:
        return {
            **_empty_rule_counts(predict is not None),
            **{name: Counter() for name in additional_models},
        }

    frames_by_group = defaultdict(Counter)
    rules_by_group = defaultdict(new_rule_counts)
    remaining = images.copy()
    stream.seek(0)
    with tarfile.open(fileobj=stream, mode="r|xz") as archive:
        for key, _, data in _fixed_members(archive, "Data"):
            if sha256(data).hexdigest() != remaining.pop(key, None):
                raise ValueError(f"fixed-camera frame changed after inventory: {key}")
            camera, winter, stem = key
            group = camera, winter
            frames = frames_by_group[group]
            frames["pairs"] += 1
            with Image.open(BytesIO(labels[key])) as label:
                truth, status = _water_mask(label)
            frames[status] += 1
            if truth is None:
                continue
            with Image.open(BytesIO(data)) as frame:
                if truth.shape != (frame.height, frame.width):
                    raise ValueError(f"frame and label dimensions differ: {stem}")
                rgb = np.asarray(frame.convert("RGB"))
            model_mask = predict(data) if predict is not None else None
            predictions = _score_frame(
                rgb, truth, status == "no_liquid_water_with_ice_or_snow", rules_by_group[group], model_mask,
                extra_predictions={name: model(data) for name, model in additional_models.items()},
            )
            if observe is not None:
                observe(key, truth, predictions)
    if remaining:
        raise ValueError("some fixed-camera frames are missing after inventory")

    total_frames: Counter[str] = Counter()
    total_rules = new_rule_counts()
    groups = []
    for (camera, winter), frames in sorted(frames_by_group.items()):
        rules = rules_by_group[camera, winter]
        groups.append({"camera": camera, "winter": winter, **_summary(frames, rules)})
        total_frames.update(frames)
        for name, counts in rules.items():
            total_rules[name].update(counts)
    return {
        "schema_version": 1,
        "dataset": "Photi-LakeIce",
        "scope": "St. Moritz fixed-camera deterministic references for noncommercial research",
        "archive_sha256": ARCHIVE_SHA256,
        "fixed_pair_list_sha256": PAIR_LIST_SHA256,
        "palette_rgba": PALETTE,
        "rule_definitions": FIXED_WATER_MASK_RULES,
        "label_policy": (
            "Exact published RGB/RGBA palette, with liquid water as foreground and ice or "
            "snow as background. Outside lake and clutter are ignored. Hold entire masks "
            "with unknown pixels or unverified encoding."
        ),
        "dry_scene_false_positive_rule": (
            "A frame with zero labeled liquid-water pixels and at least one labeled ice "
            "or snow pixel counts once when any scored pixel is predicted as water."
        ),
        "dry_pixel_false_positive_rule": (
            "The fraction of scored pixels in dry frames predicted as water, pooled over frames."
        ),
        "claim_scope": (
            "Four frozen rules, native-resolution images from one alpine lake and no model fit. "
            "Capture frames are correlated. Field camera and operator-workflow validation remain open."
        ),
        "camera_winters": groups,
        "pooled": _summary(total_frames, total_rules),
    }



def evaluate(source: Path) -> dict:
    with verified_archive(source) as stream:
        images, labels = verified_pairs(stream)
        return score_pairs(stream, images, labels)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("choose a new output file")
    try:
        report = evaluate(args.archive)
        with args.output.open("x", encoding="utf-8") as stream:
            stream.write(json.dumps(report, indent=2) + "\n")
    except (OSError, ValueError, tarfile.TarError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
