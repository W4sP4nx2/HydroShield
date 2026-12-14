"""Score the verified ROSEBUD release with a locked, reviewed MaSTr ONNX model."""

from __future__ import annotations

import argparse
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from hashlib import file_digest, sha256
from io import BytesIO
import json
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any
from zipfile import BadZipFile, ZipFile

import numpy as np
from PIL import Image

from backend.app.vision import OnnxSegmenter
from hydroshield.evaluation.evaluator import EvaluationAccumulator
from hydroshield.evaluation.fixed_water_masks import FIXED_WATER_MASK_RULES, fixed_water_masks
from hydroshield.evaluation.vision_preview import open_candidate
from hydroshield.reviewed_bundle import sha256_file, verify_reviewed_bundle


ARCHIVE_SHA256 = "15aa6d17ac5496f068639789e980cf1437e218756278972e12a666188a6274c8"
PAIR_LIST_SHA256 = "0207bb4015216c47726c792e1dddcc1e10fcbc9e3deff15d2bca2d5ea3c65349"
SIZE = (512, 384)
TRAVERSALS = (
    ("sugar-creek-2021-09-30", range(1, 301)),
    ("wabash-river-2021-07-15", range(301, 550)),
)
IMAGE_DIR = "SD/images"
MASK_DIR = "SD/intclass_binary_water_masks"
BOUNDARY_TOLERANCE = 3
REPORT_NAME = "rosebud_external_test.json"


@contextmanager
def _verified_archive(path: Path) -> Iterator[ZipFile]:
    with path.open("rb") as source:
        if file_digest(source, "sha256").hexdigest() != ARCHIVE_SHA256:
            raise ValueError("archive SHA-256 differs from the audited ROSEBUD v1.0 SD release")
        source.seek(0)
        with ZipFile(source) as archive:
            yield archive


def _frames(archive: ZipFile) -> Iterator[tuple[str, str, bytes, np.ndarray]]:
    pair_list_digest = sha256()
    for group, numbers in TRAVERSALS:
        for number in numbers:
            frame = f"{number:03d}"
            pixels = archive.read(f"{IMAGE_DIR}/{frame}.png")
            labels = archive.read(f"{MASK_DIR}/{frame}.png")
            pair_list_digest.update(
                f"{frame},{sha256(pixels).hexdigest()},{sha256(labels).hexdigest()}\n".encode("ascii")
            )
            with Image.open(BytesIO(pixels)) as image:
                if (image.format, image.mode, image.size) != ("PNG", "RGB", SIZE):
                    raise ValueError(f"invalid ROSEBUD image format for frame {frame}")
                image.load()
            with Image.open(BytesIO(labels)) as mask:
                if (mask.format, mask.mode, mask.size) != ("PNG", "L", SIZE):
                    raise ValueError(f"invalid ROSEBUD class-mask format for frame {frame}")
                truth = np.array(mask)
            if (truth > 1).any():
                raise ValueError(f"ROSEBUD frame {frame} has class IDs outside 0 and 1")
            yield group, frame, pixels, truth
    if pair_list_digest.hexdigest() != PAIR_LIST_SHA256:
        raise ValueError("ROSEBUD image and class-mask pair list differs from the audited release")


def verify_pairs(archive_path: Path) -> dict[str, Any]:
    """Verify the exact source and decode all paired files without model inference."""
    groups = {group: {"frames": 0, "dry_masks": 0} for group, _ in TRAVERSALS}
    with _verified_archive(archive_path) as archive:
        for group, _, _, truth in _frames(archive):
            groups[group]["frames"] += 1
            groups[group]["dry_masks"] += int(not truth.any())
    return {
        "status": "PAIRS_VERIFIED",
        "archive_sha256": ARCHIVE_SHA256,
        "image_and_class_mask_pair_list_sha256": PAIR_LIST_SHA256,
        "image_size": list(SIZE),
        "traversals": groups,
    }


def _score(archive: ZipFile, segmenter: OnnxSegmenter) -> dict[str, Any]:
    names = ["model", *FIXED_WATER_MASK_RULES]
    groups = {
        group: {name: EvaluationAccumulator(boundary_tolerance=BOUNDARY_TOLERANCE) for name in names}
        for group, _ in TRAVERSALS
    }
    for group, frame_id, image_bytes, truth in _frames(archive):
        frame = segmenter.inspect_frame_bytes(image_bytes)
        metrics = groups[group]
        metrics["model"].add(
            frame_id, truth, frame.water_mask, water_probability=frame.water_probability_map,
        )
        for name, mask in fixed_water_masks(frame.image_bgr[..., ::-1]):
            metrics[name].add(frame_id, truth, mask)
    return {
        group: {name: accumulator.summary() for name, accumulator in metrics.items()}
        for group, metrics in groups.items()
    }


def evaluate(archive_path: Path, run_dir: Path, reviewed_bundle: Path) -> Path:
    report_path = run_dir / REPORT_NAME
    if report_path.exists():
        raise FileExistsError(f"external test attempt already exists: {report_path}")
    refreeze = verify_reviewed_bundle(reviewed_bundle)
    segmenter, locked = open_candidate(run_dir, variant="fp32")
    if locked is None or locked.evaluation_scope != "public_camera_grouped_onnx_test":
        raise ValueError("a completed locked FP32 ONNX test is required before external evaluation")
    if locked.source_manifest_sha256 != refreeze.output_manifest_sha256:
        raise ValueError("the locked model and reviewed MaSTr bundle bind different manifests")

    with _verified_archive(archive_path) as archive:
        record = {
            "schema_version": 1,
            "evidence_scope": "noncommercial_moving_freshwater_camera_comparison",
            "started_at_utc": datetime.now(UTC).isoformat(),
            "source_doi": "10.4231/MMJ2-NH88",
            "archive_sha256": ARCHIVE_SHA256,
            "image_and_class_mask_pair_list_sha256": PAIR_LIST_SHA256,
            "mastr_refreeze_receipt_sha256": refreeze.receipt_sha256,
            "locked_candidate": locked.model_dump(mode="json"),
            "fixed_rules": FIXED_WATER_MASK_RULES,
            "boundary_tolerance_pixels": BOUNDARY_TOLERANCE,
            "claim_scope": "Segmentation on two moving-camera traversals. Pixels are not calibrated water levels.",
        }
        with report_path.open("x", encoding="utf-8") as stream:
            stream.write(json.dumps({**record, "status": "STARTED"}, indent=2) + "\n")
        by_traversal = _score(archive, segmenter)

    for path, expected in (
        (segmenter.model_path, locked.model_sha256),
        (run_dir / "locked_test_report.json", locked.locked_report_sha256),
    ):
        if sha256_file(path) != expected:
            raise ValueError(f"locked candidate changed during evaluation: {path.name}")
    payload = json.dumps(
        {**record, "status": "COMPLETE", "traversals": by_traversal}, indent=2, allow_nan=False,
    )
    stream = NamedTemporaryFile(mode="w", encoding="utf-8", dir=run_dir, delete=False)
    temporary = Path(stream.name)
    try:
        with stream:
            stream.write(payload + "\n")
        temporary.replace(report_path)
    finally:
        temporary.unlink(missing_ok=True)
    return report_path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("check", help="Verify dataset bytes, pairing and mask classes")
    check.add_argument("--archive", required=True, type=Path)
    score = commands.add_parser("evaluate", help="Score one locked candidate without tuning")
    score.add_argument("--archive", required=True, type=Path)
    score.add_argument("--run-dir", required=True, type=Path)
    score.add_argument("--reviewed-bundle", required=True, type=Path)
    args = parser.parse_args()
    try:
        if args.command == "check":
            print(json.dumps(verify_pairs(args.archive), indent=2))
        else:
            print(evaluate(args.archive, args.run_dir, args.reviewed_bundle))
    except (BadZipFile, OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
