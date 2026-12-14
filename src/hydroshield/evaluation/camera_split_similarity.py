"""Rank visually similar frame pairs that cross camera train, calibration and test."""

from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
from itertools import combinations
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from hydroshield.data_contract import resolve_dataset_path
from hydroshield.manifest import image_difference_hash, read_manifest, read_verified_manifest_file


SPLITS = {"train", "calibration", "test"}
MAX_HASH_DISTANCE = 4
THUMBNAIL_SIZE = (96, 72)
CONTACT_PAIRS = 8


@dataclass(frozen=True)
class ReviewFrame:
    path: Path
    sha256: str
    split: str
    group_id: str
    image_hash: int
    thumbnail: np.ndarray


def screen_split_similarity(manifest_path: Path) -> tuple[dict, dict[str, ReviewFrame]]:
    manifest_path = manifest_path.resolve()
    manifest_bytes = manifest_path.read_bytes()
    source = read_manifest(BytesIO(manifest_bytes))
    frame_rows = source.loc[source["modality"].eq("image") & source["split"].isin(SPLITS)]
    if frame_rows.empty or frame_rows["sample_id"].duplicated().any() or frame_rows["sample_id"].eq("").any():
        raise ValueError("split review needs camera frames with unique sample IDs")

    frames = {}
    for row in frame_rows.sort_values("sample_id").itertuples(index=False):
        path = resolve_dataset_path(row.file_path, manifest_path).resolve()
        if not path.is_relative_to(manifest_path.parent):
            raise ValueError(f"camera frame escapes its manifest directory: {row.sample_id}")
        data = read_verified_manifest_file(path, row.content_sha256)
        with Image.open(BytesIO(data)) as image:
            image_hash = image_difference_hash(image)
            rgb = image.convert("RGB").resize(THUMBNAIL_SIZE, Image.Resampling.BILINEAR)
            thumbnail = np.asarray(rgb, dtype=np.int16)
        frames[row.sample_id] = ReviewFrame(
            path, row.content_sha256, row.split, row.group_id, image_hash, thumbnail,
        )

    pairs = []
    split_counts = Counter()
    for (left_id, left), (right_id, right) in combinations(frames.items(), 2):
        if left.split == right.split:
            continue
        distance = (left.image_hash ^ right.image_hash).bit_count()
        if distance > MAX_HASH_DISTANCE:
            continue
        split_pair = "/".join(sorted((left.split, right.split)))
        split_counts[split_pair, distance] += 1
        pairs.append({
            "left_id": left_id,
            "left_split": left.split,
            "left_group": left.group_id,
            "right_id": right_id,
            "right_split": right.split,
            "right_group": right.group_id,
            "dhash_distance": distance,
            "thumbnail_rgb_mae": round(float(np.abs(left.thumbnail - right.thumbnail).mean()), 4),
        })
    pairs.sort(key=lambda item: (
        item["thumbnail_rgb_mae"], item["dhash_distance"], item["left_id"], item["right_id"],
    ))
    candidate_ids = {pair[key] for pair in pairs for key in ("left_id", "right_id")}
    return {
        "schema_version": 1,
        "evidence_class": "similarity_screen_for_human_review",
        "manifest_sha256": sha256(manifest_bytes).hexdigest(),
        "camera_frame_count": len(frames),
        "datasets": sorted(set(frame_rows["dataset"])),
        "splits": dict(sorted(Counter(item.split for item in frames.values()).items())),
        "maximum_dhash_distance": MAX_HASH_DISTANCE,
        "thumbnail_width_height": THUMBNAIL_SIZE,
        "cross_split_candidate_pairs": len(pairs),
        "candidate_sample_counts_by_split": dict(sorted(Counter(frames[key].split for key in candidate_ids).items())),
        "counts_by_split_and_distance": [
            {"splits": split_pair, "dhash_distance": distance, "candidate_pairs": count}
            for (split_pair, distance), count in sorted(split_counts.items())
        ],
        "pairs": pairs,
        "claim_scope": "Review candidates only. Pixel similarity cannot establish capture sequence provenance.",
    }, frames


def review_contact_sheet(report: dict, frames: dict[str, ReviewFrame]) -> bytes:
    selected = report["pairs"][:CONTACT_PAIRS]
    row_height = 229
    sheet = Image.new("RGB", (760, 82 + row_height * len(selected)), "#f7f9fc")
    draw = ImageDraw.Draw(sheet)
    draw.text((16, 10), "Cross-split camera similarity review", fill="#17212b")
    draw.text((16, 28), "Closest pairs by thumbnail RGB mean absolute difference", fill="#33485c")
    if report["datasets"] == ["mastr1325"]:
        attribution = "MaSTr1325 - Bovcon, Muhovic, Pers and Kristan (IROS 2019) - CC BY 4.0"
        draw.text((16, 46), attribution, fill="#33485c")
    if not selected:
        draw.text((16, 63), "No pairs met the screening threshold.", fill="#33485c")
    for index, pair in enumerate(selected):
        y = 72 + index * row_height
        distance = pair["dhash_distance"]
        mae = pair["thumbnail_rgb_mae"]
        draw.text((16, y), f"{index + 1}. dHash distance {distance} | RGB MAE {mae:.2f} / 255", fill="#17212b")
        for x, side in ((16, "left"), (380, "right")):
            sample_id = pair[f"{side}_id"]
            frame = frames[sample_id]
            draw.text((x, y + 16), f"{sample_id}   {frame.split}", fill="#17212b")
            data = read_verified_manifest_file(frame.path, frame.sha256)
            with Image.open(BytesIO(data)) as original:
                rgb = original.convert("RGB")
                rgb.thumbnail((340, 190), Image.Resampling.LANCZOS)
            sheet.paste(rgb, (x, y + 32))
    output = BytesIO()
    sheet.save(output, format="PNG")
    return output.getvalue()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--contact-sheet", type=Path)
    args = parser.parse_args()
    outputs = [path.resolve() for path in (args.output, args.contact_sheet) if path is not None]
    if len(outputs) != len(set(outputs)) or any(path.exists() for path in outputs):
        parser.error("choose distinct new output paths")
    try:
        report, frames = screen_split_similarity(args.manifest)
        if args.contact_sheet is not None:
            picture = review_contact_sheet(report, frames)
            with args.contact_sheet.open("xb") as stream:
                stream.write(picture)
        with args.output.open("x", encoding="utf-8") as stream:
            stream.write(json.dumps(report, indent=2, allow_nan=False) + "\n")
    except (KeyError, OSError, ValueError) as error:
        parser.error(str(error))
    print(f"Recorded {report['cross_split_candidate_pairs']} cross-split review candidates.")


if __name__ == "__main__":
    main()
