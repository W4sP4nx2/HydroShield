"""Evaluate one locked FP32 ONNX candidate on the audited St. Moritz camera pairs."""

from __future__ import annotations

import argparse
from csv import DictReader
from datetime import UTC, datetime
from io import StringIO
import json
from pathlib import Path
import re
import tarfile
from tempfile import NamedTemporaryFile

from hydroshield.manifest import read_verified_manifest_file
from hydroshield.reviewed_bundle import sha256_file, verify_reviewed_bundle

from .fixed_water_masks import FIXED_WATER_MASK_RULES
from .photi_lakeice_baselines import (
    ARCHIVE_SHA256,
    PAIR_LIST_SHA256,
    score_pairs,
    verified_archive,
    verified_pairs,
)
from .vision_preview import open_candidate


REPORT_NAME = "photi_lakeice_external_test.json"
COMPARISON_METRICS = (
    "water_iou", "water_recall", "dry_scene_false_positive_rate", "dry_pixel_false_positive_rate",
)


def _reviewed_image_hashes(path: Path, digest: str, expected_rows: int) -> set[str]:
    manifest = read_verified_manifest_file(path, digest)
    rows = list(DictReader(StringIO(manifest.decode("utf-8"))))
    hashes: set[str] = set()
    if len(rows) != expected_rows:
        raise ValueError("reviewed MaSTr manifest row count does not match the refreeze")
    for row in rows:
        image_hash = row.get("content_sha256") or ""
        if (
            row.get("modality") != "image" or row.get("dataset") != "mastr1325"
            or re.fullmatch(r"[a-f0-9]{64}", image_hash) is None
        ):
            raise ValueError("reviewed MaSTr manifest must bind every image by SHA-256")
        hashes.add(image_hash)
    return hashes


def _comparisons(group: dict) -> dict:
    metrics = group["rules"]
    candidate = metrics["model"]
    if any(
        candidate[key] != metrics["all_background"][key]
        for key in ("valid_pixels", "dry_frames", "dry_valid_pixels")
    ):
        raise ValueError("the candidate and fixed rules were scored on different support")
    delta = {}
    for rule in FIXED_WATER_MASK_RULES:
        reference = metrics[rule]
        delta[rule] = {
            key: candidate[key] - reference[key]
            if candidate[key] is not None and reference[key] is not None else None
            for key in COMPARISON_METRICS
        }
    return {"candidate_minus_rule": delta, **group}


def evaluate(source: Path, run_dir: Path, reviewed_bundle: Path) -> Path:
    report_path = run_dir / REPORT_NAME
    if report_path.exists():
        raise FileExistsError(f"external test attempt already exists: {report_path}")
    refreeze = verify_reviewed_bundle(reviewed_bundle)
    segmenter, locked = open_candidate(run_dir, variant="fp32")
    if locked is None or locked.evaluation_scope != "public_camera_grouped_onnx_test":
        raise ValueError("a completed locked FP32 ONNX test is required before external evaluation")
    if locked.source_manifest_sha256 != refreeze.output_manifest_sha256:
        raise ValueError("the locked model and reviewed MaSTr bundle bind different manifests")
    manifest = reviewed_bundle / "manifest.csv"
    reviewed_hashes = _reviewed_image_hashes(
        manifest, refreeze.output_manifest_sha256, refreeze.output_sample_count,
    )

    with verified_archive(source) as stream:
        images, labels = verified_pairs(stream)
        if any(digest in reviewed_hashes for digest in images.values()):
            raise ValueError("an external camera image is byte-identical to an image in reviewed MaSTr")
        record = {
            "schema_version": 1,
            "status": "STARTED",
            "scope": "St. Moritz fixed-camera locked FP32 ONNX comparison for noncommercial research",
            "started_at_utc": datetime.now(UTC).isoformat(),
            "archive_sha256": ARCHIVE_SHA256,
            "fixed_pair_list_sha256": PAIR_LIST_SHA256,
            "mastr_refreeze_receipt_sha256": refreeze.receipt_sha256,
            "locked_candidate": locked.model_dump(mode="json"),
            "exact_image_byte_overlap": {
                "reviewed_mastr_rows": refreeze.output_sample_count,
                "fixed_photi_frames": len(images),
                "matching_file_sha256_pairs": 0,
            },
            "claim_scope": (
                "One alpine lake with repeated captures and a model frozen before scoring. "
                "Byte-identical file screening covers the reviewed MaSTr manifest. Near-duplicate "
                "and base checkpoint pretraining overlap are unresolved. Field validation requires "
                "separate authorized site data."
            ),
        }
        with report_path.open("x", encoding="utf-8") as handle:
            handle.write(json.dumps(record, indent=2) + "\n")
        metrics = score_pairs(
            stream, images, labels, lambda data: segmenter.inspect_frame_bytes(data).water_mask,
        )

    for path, expected in (
        (segmenter.model_path, locked.model_sha256),
        (run_dir / "locked_test_report.json", locked.locked_report_sha256),
        (manifest, refreeze.output_manifest_sha256),
    ):
        if sha256_file(path) != expected:
            raise ValueError(f"locked evaluation input changed during evaluation: {path.name}")
    report = {
        **metrics,
        **record,
        "status": "COMPLETE",
        "rule_definitions": {**FIXED_WATER_MASK_RULES, "model": "Locked FP32 ONNX water mask."},
        "camera_winters": [_comparisons(group) for group in metrics["camera_winters"]],
        "pooled": _comparisons(metrics["pooled"]),
    }
    temporary = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=run_dir, delete=False) as handle:
            temporary = Path(handle.name)
            handle.write(json.dumps(report, indent=2, allow_nan=False) + "\n")
        temporary.replace(report_path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return report_path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", required=True, type=Path)
    parser.add_argument("--run-dir", required=True, type=Path)
    parser.add_argument("--reviewed-bundle", required=True, type=Path)
    args = parser.parse_args()
    try:
        print(evaluate(args.archive, args.run_dir, args.reviewed_bundle))
    except (OSError, ValueError, tarfile.TarError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
