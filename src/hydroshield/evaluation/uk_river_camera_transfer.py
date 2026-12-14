"""Replay the fixed published segmentation reference at four UK camera sites."""

from __future__ import annotations

import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path

import numpy as np
from PIL import Image

from hydroshield.evaluation.evaluator import EvaluationAccumulator
from hydroshield.evaluation.fixed_water_masks import FIXED_WATER_MASK_RULES, fixed_water_masks
from hydroshield.evaluation.local_optical import PublishedWaterMask
from hydroshield.evaluation.uk_river_camera_audit import SITE_COUNTS, _full_archive, _paired_members
from hydroshield.evaluation.waterline_columns import first_water_rows, waterline_counts
from hydroshield.manifest import image_difference_hash
from hydroshield.pipelines.prepare_satellite_context import sha256_file


SIZE = (512, 384)
PRETRAINED = "published_segformer_onnx"
ARMS = (PRETRAINED, *FIXED_WATER_MASK_RULES)
TOLERANCE = 3
THUMBNAIL_SIZE = (96, 72)


def _fingerprint(image: Image.Image) -> tuple[int, np.ndarray]:
    thumb = image.resize(THUMBNAIL_SIZE, Image.Resampling.BILINEAR)
    return image_difference_hash(image), np.asarray(thumb, dtype=np.int16)


def _mastr_fingerprints(path: Path) -> dict:
    refs = {}
    for file in sorted(path.glob("*.jpg")):
        with Image.open(file) as image:
            refs[file.name] = _fingerprint(image)
    if len(refs) != 1325:
        raise ValueError("the overlap screen needs all 1,325 original MaSTr1325 JPEGs")
    return refs


def _waterline_counts(reference: np.ndarray, prediction: np.ndarray) -> tuple[int, int, float]:
    return waterline_counts(
        first_water_rows(reference), first_water_rows(prediction), height=reference.shape[0],
    )


def evaluate(archive: Path, scope_path: Path, mask_audit: Path, full_audit: Path, models: Path,
             mastr_images: Path) -> dict:
    scope = json.loads(scope_path.read_bytes())
    if sha256_file(mask_audit) != scope["prior_mask_audit_sha256"]:
        raise ValueError("initial mask inventory differs from the frozen scope")
    audit = json.loads(full_audit.read_bytes())
    if (
        audit["evidence_class"] != "FULL_PUBLISHER_ARCHIVE_DATA_AUDIT"
        or audit["decoded_cross_site_image_digest_groups"]
        or any(audit["sites"][site]["decoded_images"] != count for site, count in SITE_COUNTS.items())
    ):
        raise ValueError("comparison requires the verified full archive without exact cross-site duplicates")

    mask_inventory = {
        (row["site"], row["frame_id"]): row for row in json.loads(mask_audit.read_bytes())["manifest"]
    }
    file_inventory = {(row["site"], row["frame_id"]): row for row in audit["manifest"]}
    expected_keys = set(mask_inventory)
    if expected_keys != set(file_inventory):
        raise ValueError("different frame roster from the initial mask audit")

    predictor = PublishedWaterMask(models)
    mastr = _mastr_fingerprints(mastr_images)
    similar = []
    minimum_distance = 64
    results = {}
    with _full_archive(archive) as (source, archive_sha):
        if archive_sha != audit["verified_full_archive_sha256"]:
            raise ValueError("archive SHA-256 differs from the full audit")
        rosters = _paired_members(source)
        if set(scope["selected_frames"]) != set(rosters):
            raise ValueError("the frozen plan must cover all four camera sites")
        for site, frame_ids in rosters.items():
            ordered = sorted(frame_ids, key=int)
            chosen = [ordered[((2 * i + 1) * len(ordered)) // 24] for i in range(12)]
            if chosen != scope["selected_frames"][site]:
                raise ValueError(f"frame roster changed in the frozen selection: {site}")
            scores = {arm: EvaluationAccumulator(boundary_tolerance=TOLERANCE) for arm in ARMS}
            waterline = {arm: [0, 0, 0.0] for arm in ARMS}
            rows = []
            for stem in chosen:
                jpg_path, png_path = frame_ids[stem]
                image_data, mask_data = source.read(jpg_path), source.read(png_path)
                inventory = file_inventory[site, stem]
                mask_digest = sha256(mask_data).hexdigest()
                if mask_digest != inventory["mask_sha256"] or mask_digest != mask_inventory[site, stem]["mask_sha256"]:
                    raise ValueError(f"verified mask changed: {site}/{stem}")
                with Image.open(BytesIO(image_data)) as image, Image.open(BytesIO(mask_data)) as mask:
                    rgb = np.array(image)
                    if sha256(rgb.tobytes()).hexdigest() != inventory["decoded_rgb_sha256"]:
                        raise ValueError(f"verified RGB changed: {site}/{stem}")
                    fingerprint, thumb = _fingerprint(image)
                    study_rgb = np.asarray(image.resize(SIZE, Image.Resampling.BILINEAR))
                    reference = np.asarray(mask.resize(SIZE, Image.Resampling.NEAREST))
                for mastr_name, (other, mastr_thumb) in mastr.items():
                    distance = (fingerprint ^ other).bit_count()
                    minimum_distance = min(minimum_distance, distance)
                    if distance <= 4:
                        mae = float(np.abs(thumb - mastr_thumb).mean())
                        similar.append({"site": site, "frame": stem, "mastr_image": mastr_name,
                                        "dhash_distance": distance, "thumbnail_rgb_mae": mae})
                        if mae <= 8:
                            raise ValueError(f"near-identical cross-source pair requires review: {site}/{stem}")
                prediction = predictor(rgb, target_shape=reference.shape)
                for arm, estimated in ((PRETRAINED, prediction), *fixed_water_masks(study_rgb)):
                    scores[arm].add(stem, reference, estimated)
                    for index, count in enumerate(_waterline_counts(reference, estimated)):
                        waterline[arm][index] += count
                rows.append({
                    "frame_id": stem, "image_member": jpg_path, "mask_member": png_path,
                    "image_sha256": sha256(image_data).hexdigest(), "mask_sha256": mask_digest,
                    "captured_at_utc": None,
                })
            methods = {}
            for arm in ARMS:
                columns, predicted, squared = waterline[arm]
                if not columns:
                    raise ValueError(f"reference waterline is unsupported: {site}")
                methods[arm] = {
                    "metrics": scores[arm].summary(),
                    "waterline": {
                        "reference_columns": columns, "predicted_columns": predicted,
                        "coverage": predicted / columns, "penalized_normalized_rmse": (squared / columns) ** 0.5,
                    },
                    "samples": scores[arm].samples,
                }
            results[site] = {"rows": rows, "metrics": methods}

    site_equal = {
        arm: {
            "mean_camera_water_iou": float(np.mean([
                result["metrics"][arm]["metrics"]["pooled"]["water_iou"] for result in results.values()
            ])),
            "mean_camera_boundary_f1": float(np.mean([
                result["metrics"][arm]["metrics"]["macro"]["mean_boundary_f1"] for result in results.values()
            ])),
            "mean_camera_normalized_waterline_rmse": float(np.mean([
                result["metrics"][arm]["waterline"]["penalized_normalized_rmse"] for result in results.values()
            ])),
        } for arm in ARMS
    }
    candidate = site_equal[PRETRAINED]
    site_ious = {
        site: result["metrics"][PRETRAINED]["metrics"]["pooled"]["water_iou"]
        for site, result in results.items()
    }
    required = scope["advancement"]
    passes = (
        len(site_ious) == required["sites_required"]
        and sum(iou >= 0.82 for iou in site_ious.values()) >= required["minimum_sites_water_iou_at_least_0_82"]
        and min(site_ious.values()) >= required["minimum_any_site_water_iou"]
        and candidate["mean_camera_boundary_f1"] >= required["minimum_macro_boundary_f1"]
        and all(candidate["mean_camera_water_iou"] - site_equal[arm]["mean_camera_water_iou"]
                >= required["minimum_macro_iou_gain_over_each_fixed_reference"] for arm in FIXED_WATER_MASK_RULES)
    )
    return {
        "schema_version": 1, "model": predictor.identity, "scope_sha256": sha256_file(scope_path),
        "full_archive_audit_sha256": sha256_file(full_audit), "archive_sha256": archive_sha, "scope": scope,
        "similarity_screen": {"pairs": len(mastr) * sum(map(len, scope["selected_frames"].values())),
                              "minimum_dhash_distance": minimum_distance, "candidate_pairs": similar},
        "camera_equal_summary": site_equal, "sites": results,
        "decision": "ADVANCE_TO_INDEPENDENT_CAMERA_REVIEW" if passes else "HOLD_ADVANCEMENT",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("archive", "scope", "mask-audit", "full-audit", "models", "mastr-images", "output"):
        parser.add_argument(f"--{option}", type=Path, required=True)
    args = parser.parse_args()
    report = evaluate(args.archive, args.scope, args.mask_audit, args.full_audit, args.models, args.mastr_images)
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, indent=2, sort_keys=True, allow_nan=False)
        stream.write("\n")


if __name__ == "__main__":
    main()
