"""Extract serving shoreline rows for one approved camera and gauge cohort."""

from datetime import UTC, datetime
from io import BytesIO
from math import isfinite
from pathlib import Path
from typing import Literal

from PIL import Image

from backend.app.vision import OnnxSegmenter
from backend.app.vision.preprocess import SensorDegradedError
from hydroshield.camera_stage import CameraStagePlan, StageObservation, StageRoster
from hydroshield.evaluation.benchmark_target_camera import read_bound_bytes, read_capture
from hydroshield.evaluation.camera_fingerprints import native_rgb_sha256, serving_rgb_sha256
from hydroshield.vision_capture import VisionCaptureIndex
from hydroshield.vision_target_sources import FrozenCalibration


def score_stage_pairs(
    *,
    plan: CameraStagePlan,
    role: Literal["calibration", "validation"],
    pairs_path: Path,
    capture_index_path: Path,
    data_root: Path,
    model_path: Path,
    vision_calibration_path: Path,
    disjoint_from: tuple[StageObservation, ...] = (),
) -> tuple[StageObservation, ...]:
    """Verify the requested paired cohort and score its pinned frames only."""
    if role not in ("calibration", "validation"):
        raise ValueError("camera stage role must be calibration or validation")
    if role == "validation" and not disjoint_from:
        raise ValueError("camera stage validation requires scored calibration pairs for overlap checks")

    pairs_sha256 = plan.calibration_pairs_sha256 if role == "calibration" else plan.validation_pairs_sha256
    roster = StageRoster.model_validate_json(read_bound_bytes(pairs_path, pairs_sha256, f"{role} pairs"))
    if roster.role != role:
        raise ValueError("camera stage pairs have a different role")
    if (roster.gauge_id, roster.gauge_datum, roster.gauge_source_revision) != (
        plan.gauge_id, plan.gauge_datum, plan.gauge_source_revision,
    ):
        raise ValueError("camera stage gauge ID, datum, or source revision differs from the approved plan")
    index = VisionCaptureIndex.model_validate_json(
        read_bound_bytes(capture_index_path, roster.capture_index_sha256, f"{role} capture index")
    )
    vision_calibration = FrozenCalibration.model_validate_json(
        read_bound_bytes(vision_calibration_path, plan.vision_calibration_sha256, "vision calibration")
    )

    dependency_fields = ("event_id", "capture_sequence_id", "duplicate_group_id")
    calibration_dependencies = {
        field: {getattr(pair, field) for pair in disjoint_from} for field in dependency_fields
    }
    seen_identities: dict[str, set[str | datetime]] = {
        "capture_record_id": {pair.capture_record_id for pair in disjoint_from},
        "frame_sha256": {pair.frame_sha256 for pair in disjoint_from},
        "gauge_reading_id": {pair.gauge_reading_id for pair in disjoint_from},
        "gauge_observed_at_utc": {pair.gauge_observed_at_utc.astimezone(UTC) for pair in disjoint_from},
    }
    seen_rgb_digests = {
        digest for pair in disjoint_from for digest in (pair.native_rgb_sha256, pair.serving_rgb_sha256)
    }
    indexed = {capture.record_id: (name, capture) for name, capture in index.frames.items()}
    expected_capture = (plan.jurisdiction, plan.basin_id, plan.station_id, plan.camera_id, plan.source_revision)
    dependency_events: dict[tuple[str, str], str] = {}
    for pair in roster.pairs:
        if pair.capture_record_id not in indexed:
            raise ValueError(f"camera stage capture is absent from the index: {pair.capture_record_id}")
        _, capture = indexed[pair.capture_record_id]
        if (
            capture.jurisdiction, capture.basin_id, capture.station_id, capture.camera_id, capture.source_revision,
        ) != expected_capture:
            raise ValueError(f"camera stage capture has a different scope or source revision: {capture.record_id}")
        gauge_time = pair.gauge_observed_at_utc.astimezone(UTC)
        camera_time = capture.observed_at_utc.astimezone(UTC)
        if abs((camera_time - gauge_time).total_seconds()) > plan.max_clock_skew_seconds:
            raise ValueError(f"camera stage capture exceeds approved clock skew: {capture.record_id}")
        for field, value in (
            ("capture_record_id", capture.record_id),
            ("frame_sha256", capture.frame_sha256),
            ("gauge_reading_id", pair.gauge_reading_id),
            ("gauge_observed_at_utc", gauge_time),
        ):
            if value in seen_identities[field]:
                raise ValueError(f"camera stage pair repeats {field} within the cohort or calibration: {capture.record_id}")
            seen_identities[field].add(value)
        for field in dependency_fields:
            identifier = getattr(pair, field)
            if identifier in calibration_dependencies[field]:
                raise ValueError(f"camera stage pair has {field} overlap with calibration: {capture.record_id}")
            if field != "event_id" and dependency_events.setdefault((field, identifier), pair.event_id) != pair.event_id:
                raise ValueError(f"camera stage {field} spans multiple events: {capture.record_id}")

    root = data_root.resolve(strict=True)
    segmenter = OnnxSegmenter(
        model_path,
        conformal_qhat=None,
        model_sha256=plan.model_sha256,
        mask_threshold=vision_calibration.mask_threshold,
        cpu_threads=plan.cpu_threads,
    )
    segmenter.ensure_ready()
    height, width = plan.frame_height_px, plan.frame_width_px
    observations: list[StageObservation] = []
    for pair in roster.pairs:
        name, capture = indexed[pair.capture_record_id]
        data = read_capture(root, name, capture)
        with Image.open(BytesIO(data)) as image:
            native_digest = native_rgb_sha256(image.convert("RGB"))
        serving_digest = serving_rgb_sha256(data)
        rgb_digests = {native_digest, serving_digest}
        if not rgb_digests.isdisjoint(seen_rgb_digests):
            raise ValueError(f"camera stage capture repeats native or serving RGB: {capture.record_id}")
        seen_rgb_digests.update(rgb_digests)

        try:
            frame = segmenter.inspect_frame_bytes(data)
        except SensorDegradedError as exc:
            raise ValueError(f"camera stage capture is degraded: {capture.record_id}: {exc}") from exc
        if frame.image_bgr.shape[:2] != (height, width) or frame.water_mask.shape != (height, width):
            raise ValueError(f"camera stage capture differs from the approved decoded geometry: {capture.record_id}")
        row = frame.result.waterline_y_px
        if row is None or not isfinite(row) or not 0 < row < height - 1 or not any(
            0 <= x < width and 0 < y < height - 1 and frame.water_mask[y, x] and not frame.water_mask[y - 1, x]
            for x, y in frame.result.shoreline_points
        ):
            raise ValueError(f"camera stage capture has no visible interior shoreline: {capture.record_id}")
        observations.append(StageObservation(
            **pair.model_dump(),
            capture_observed_at_utc=capture.observed_at_utc.astimezone(UTC),
            frame_sha256=capture.frame_sha256,
            native_rgb_sha256=native_digest,
            serving_rgb_sha256=serving_digest,
            shoreline_row_px=row,
        ))
    return tuple(observations)
