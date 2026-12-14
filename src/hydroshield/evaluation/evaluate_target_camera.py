"""Score one approved ONNX model on a frozen, independently labeled camera holdout."""

import argparse
from collections import defaultdict
from datetime import UTC, datetime
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path, PurePosixPath
from statistics import mean
from tempfile import NamedTemporaryFile
from typing import Literal

from PIL import Image
from pydantic import BaseModel, ConfigDict, Field

from backend.app.vision import OnnxSegmenter
from hydroshield.data_contract import MaskMapping
from hydroshield.evaluation.camera_fingerprints import native_rgb_sha256, serving_rgb_sha256
from hydroshield.evaluation.evaluator import EvaluationAccumulator
from hydroshield.manifest import load_binary_mask
from hydroshield.vision_capture import Identifier, VisionCaptureIndex
from hydroshield.vision_metrics import Sha256
from hydroshield.vision_target_sources import FrozenCalibration, TargetEvaluationEvidence, TargetVisionApproval


MASK_MAPPING = MaskMapping(water_values=(1,), background_values=(0,), ignore_values=(255,))


class FrozenInput(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)


class HoldoutFrame(FrozenInput):
    capture_record_id: Identifier
    mask_path: str
    mask_sha256: Sha256
    label_adjudication_id: Identifier
    event_id: Identifier
    capture_sequence_id: Identifier
    duplicate_group_id: Identifier


class TargetHoldout(FrozenInput):
    """Approved independent labels keyed to a separate capture index."""

    schema_version: Literal[1]
    evidence_class: Literal["approved_target_camera_holdout"]
    capture_index_sha256: Sha256
    development_inventory_sha256: Sha256
    frames: tuple[HoldoutFrame, ...] = Field(min_length=1)


class DevelopmentFrame(FrozenInput):
    role: Literal["train", "calibration", "development"]
    frame_sha256: Sha256
    native_rgb_sha256: Sha256
    serving_rgb_sha256: Sha256
    event_id: Identifier | None
    capture_sequence_id: Identifier | None
    duplicate_group_id: Identifier


class DevelopmentInventory(FrozenInput):
    """Reviewed train, calibration and other development frame fingerprints.

    Event, sequence and duplicate group keys use the same stable namespace
    as the target manifest. Null event or sequence IDs identify development
    sources that lack those identifiers and can be checked by fingerprint.
    """

    schema_version: Literal[2]
    evidence_class: Literal["vision_development_inventory"]
    model_sha256: Sha256
    calibration_sha256: Sha256
    frames: tuple[DevelopmentFrame, ...] = Field(min_length=1)


def _read_verified(path: Path, digest: str, label: str) -> bytes:
    data = path.read_bytes()
    if sha256(data).hexdigest() != digest:
        raise ValueError(f"{label} SHA-256 differs from its approved input")
    return data


def _capture_path(root: Path, name: str) -> Path:
    relative = PurePosixPath(name)
    if (
        not relative.parts or relative.is_absolute() or relative.as_posix() != name
        or ".." in relative.parts or any(character in name for character in ("\\", ":", "\x00"))
    ):
        raise ValueError("holdout paths must be canonical paths relative to the data root")
    path = root / name
    if path.resolve(strict=True) != path or not path.is_file():
        raise ValueError("holdout paths must resolve to their registered files")
    return path


def _native_rgb_digest(data: bytes) -> str:
    with Image.open(BytesIO(data)) as image:
        return native_rgb_sha256(image.convert("RGB"))


def _write_attempt(path: Path, payload: dict) -> None:
    staged = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as stream:
            staged = Path(stream.name)
            json.dump(payload, stream, indent=2, allow_nan=False)
            stream.write("\n")
        staged.replace(path)
    finally:
        if staged is not None:
            staged.unlink(missing_ok=True)


def score_target_holdout(
    *,
    approval_path: Path,
    approved_acceptance_sha256: str,
    holdout_path: Path,
    capture_index_path: Path,
    development_inventory_path: Path,
    data_root: Path,
    model_path: Path,
    calibration_path: Path,
    output: Path,
) -> TargetEvaluationEvidence:
    approval = TargetVisionApproval.model_validate_json(
        _read_verified(approval_path, approved_acceptance_sha256, "acceptance contract"),
    )
    holdout = TargetHoldout.model_validate_json(
        _read_verified(holdout_path, approval.holdout_sha256, "holdout"),
    )
    captures = VisionCaptureIndex.model_validate_json(
        _read_verified(capture_index_path, holdout.capture_index_sha256, "capture index"),
    )
    development = DevelopmentInventory.model_validate_json(
        _read_verified(development_inventory_path, holdout.development_inventory_sha256, "development inventory"),
    )
    calibration = FrozenCalibration.model_validate_json(
        _read_verified(calibration_path, approval.calibration_sha256, "calibration"),
    )
    if (development.model_sha256, development.calibration_sha256) != (
        approval.model_sha256, approval.calibration_sha256,
    ):
        raise ValueError("development inventory belongs to a different model or calibration")
    _read_verified(model_path, approval.model_sha256, "ONNX model")
    root = data_root.resolve(strict=True)

    registered = {capture.record_id: (name, capture) for name, capture in captures.frames.items()}
    development_groups = {
        field: {getattr(row, field) for row in development.frames}
        for field in ("event_id", "capture_sequence_id", "duplicate_group_id")
    }
    development_file_digests = {row.frame_sha256 for row in development.frames}
    development_rgb_digests = {row.native_rgb_sha256 for row in development.frames}
    development_serving_digests = {row.serving_rgb_sha256 for row in development.frames}
    holdout_record_ids: set[str] = set()
    holdout_mask_paths: set[str] = set()
    holdout_file_digests: set[str] = set()
    holdout_cameras: set[str] = set()
    holdout_events_by_dependency: dict[tuple[str, str], str] = {}
    approved_scope = (approval.jurisdiction, approval.basin_id, approval.station_id)
    for row in holdout.frames:
        entry = registered.get(row.capture_record_id)
        if entry is None:
            raise ValueError("holdout record is missing from the frozen capture index")
        _, capture = entry
        if (
            row.capture_record_id in holdout_record_ids or row.mask_path in holdout_mask_paths
            or capture.frame_sha256 in holdout_file_digests
        ):
            raise ValueError("holdout repeats a capture, file digest or mask path")
        if (
            (capture.jurisdiction, capture.basin_id, capture.station_id) != approved_scope
            or capture.camera_id not in approval.camera_ids
        ):
            raise ValueError("holdout capture is outside the approved station or camera scope")
        if (
            capture.frame_sha256 in development_file_digests
            or any(getattr(row, field) in groups for field, groups in development_groups.items())
        ):
            raise ValueError("holdout shares a file or dependency group with development data")
        for field in ("capture_sequence_id", "duplicate_group_id"):
            dependency = (field, getattr(row, field))
            event = holdout_events_by_dependency.setdefault(dependency, row.event_id)
            if event != row.event_id:
                raise ValueError(f"holdout shares {field} across different events")
        holdout_record_ids.add(row.capture_record_id)
        holdout_mask_paths.add(row.mask_path)
        holdout_file_digests.add(capture.frame_sha256)
        holdout_cameras.add(capture.camera_id)
    if holdout_cameras != set(approval.camera_ids):
        raise ValueError("holdout does not cover every approved camera")

    # The approved dossier owns this directory. Keep the attempt on every
    # post-reservation failure so a second invocation cannot overwrite it.
    output.mkdir()
    attempt_path = output / "attempt.json"
    attempt = {
        "status": "STARTED",
        "started_at_utc": datetime.now(UTC).isoformat(),
        "acceptance_contract_sha256": approved_acceptance_sha256,
        "holdout_sha256": approval.holdout_sha256,
        "model_sha256": approval.model_sha256,
    }
    _write_attempt(attempt_path, attempt)
    tolerance = approval.limits.boundary_tolerance_px
    segmenter = OnnxSegmenter(
        model_path,
        conformal_qhat=calibration.conformal_qhat,
        mask_threshold=calibration.mask_threshold,
        model_sha256=approval.model_sha256,
        cpu_threads=approval.cpu_threads,
        max_concurrent_inferences=approval.max_concurrent_inferences,
    )
    accumulator = EvaluationAccumulator(boundary_tolerance=tolerance)
    boundaries: dict[str, list[float]] = defaultdict(list)
    holdout_rgb_digests: set[str] = set()
    holdout_serving_digests: set[str] = set()
    current_record_id: str | None = None
    evaluated_frames = evaluated_dry_frames = dry_false_positive_frames = 0
    try:
        for row in holdout.frames:
            current_record_id = row.capture_record_id
            image_name, capture = registered[row.capture_record_id]
            image_path = _capture_path(root, image_name)
            with image_path.open("rb") as stream:
                image_bytes = stream.read(capture.frame_bytes + 1)
            if len(image_bytes) != capture.frame_bytes or sha256(image_bytes).hexdigest() != capture.frame_sha256:
                raise ValueError("holdout frame bytes differ from the frozen capture")
            rgb_sha256 = _native_rgb_digest(image_bytes)
            if rgb_sha256 in development_rgb_digests or rgb_sha256 in holdout_rgb_digests:
                raise ValueError("holdout repeats native RGB content within test or development")
            holdout_rgb_digests.add(rgb_sha256)
            serving_sha256 = serving_rgb_sha256(image_bytes)
            if serving_sha256 in development_serving_digests or serving_sha256 in holdout_serving_digests:
                raise ValueError("holdout repeats serving RGB content within test or development")
            holdout_serving_digests.add(serving_sha256)
            mask = _read_verified(_capture_path(root, row.mask_path), row.mask_sha256, "holdout mask")
            truth = load_binary_mask(BytesIO(mask), MASK_MAPPING)
            frame = segmenter.inspect_frame_bytes(image_bytes)
            metrics = accumulator.add(row.capture_record_id, truth, frame.water_mask)
            if metrics["valid_pixels"] == 0:
                raise ValueError("holdout mask has no scored pixels")
            evaluated_frames += 1
            if metrics["target_boundary_pixels"]:
                boundaries[row.event_id].append(metrics["boundary_f1"])
            if metrics["true_positive"] + metrics["false_negative"] == 0:
                evaluated_dry_frames += 1
                dry_false_positive_frames += int(metrics["false_positive"] > 0)
        current_record_id = None
        if not boundaries:
            raise ValueError("holdout contains no scored reference boundaries")
        result = TargetEvaluationEvidence.model_validate({
            "schema_version": 2,
            "evidence_class": "target_site_grouped_onnx_test",
            "acceptance_contract_sha256": approved_acceptance_sha256,
            "model_sha256": approval.model_sha256,
            "calibration_sha256": approval.calibration_sha256,
            "holdout_sha256": approval.holdout_sha256,
            "development_inventory_sha256": holdout.development_inventory_sha256,
            "development_inventory_schema_version": development.schema_version,
            "evaluated_frames": evaluated_frames,
            "evaluated_groups": len({row.event_id for row in holdout.frames}),
            "boundary_tolerance_px": tolerance,
            "boundary_f1": mean(mean(values) for values in boundaries.values()),
            "evaluated_dry_frames": evaluated_dry_frames,
            "dry_false_positive_frames": dry_false_positive_frames,
        })
        evidence_path = output / "target_evaluation.json"
        with evidence_path.open("x", encoding="utf-8") as stream:
            stream.write(result.model_dump_json(indent=2) + "\n")
        failure_reasons = []
        if result.boundary_f1 < approval.limits.min_boundary_f1:
            failure_reasons.append("BOUNDARY_F1_BELOW_LIMIT")
        if evaluated_dry_frames < approval.limits.min_dry_frames:
            failure_reasons.append("INSUFFICIENT_DRY_FRAMES")
        elif dry_false_positive_frames / evaluated_dry_frames > approval.limits.max_dry_frame_false_positive_rate:
            failure_reasons.append("DRY_FRAME_FALSE_POSITIVE_RATE_ABOVE_LIMIT")
        _write_attempt(attempt_path, {
            **attempt,
            "status": "HOLD" if failure_reasons else "MEASURED",
            "acceptance_failures": failure_reasons,
            "events_with_reference_boundaries": len(boundaries),
            "frames_with_reference_boundaries": sum(map(len, boundaries.values())),
            "target_evaluation_sha256": sha256(evidence_path.read_bytes()).hexdigest(),
        })
    except Exception as error:
        _write_attempt(attempt_path, {
            **attempt, "status": "FAILED", "error_type": type(error).__name__,
            "failed_capture_record_id": current_record_id, "evaluated_frames": evaluated_frames,
        })
        raise
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--approval", type=Path, required=True)
    parser.add_argument("--approved-acceptance-sha256", required=True)
    parser.add_argument("--holdout", type=Path, required=True)
    parser.add_argument("--capture-index", type=Path, required=True)
    parser.add_argument("--development-inventory", type=Path, required=True)
    parser.add_argument("--data-root", type=Path, required=True)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--calibration", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True, help="new directory in the approved dossier")
    args = parser.parse_args()
    try:
        score_target_holdout(
            approval_path=args.approval,
            approved_acceptance_sha256=args.approved_acceptance_sha256,
            holdout_path=args.holdout,
            capture_index_path=args.capture_index,
            development_inventory_path=args.development_inventory,
            data_root=args.data_root,
            model_path=args.model,
            calibration_path=args.calibration,
            output=args.output,
        )
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(args.output / "target_evaluation.json")


if __name__ == "__main__":
    main()
