"""Extract uncalibrated serving scores from one approved camera roster."""

from io import BytesIO
from pathlib import Path
from typing import Literal

from PIL import Image

from backend.app.vision import OnnxSegmenter
from hydroshield.camera_confidence import ConfidencePlan, ConfidenceRoster, ScoredFrame
from hydroshield.evaluation.benchmark_target_camera import read_bound_bytes, read_capture
from hydroshield.evaluation.camera_fingerprints import native_rgb_sha256, serving_rgb_sha256
from hydroshield.evaluation.evaluate_target_camera import DevelopmentInventory
from hydroshield.vision_capture import VisionCaptureIndex
from hydroshield.vision_target_sources import FrozenCalibration


def score_roster(
    *,
    plan: ConfidencePlan,
    role: Literal["calibration", "evaluation"],
    roster_path: Path,
    capture_index_path: Path,
    development_inventory_path: Path,
    data_root: Path,
    model_path: Path,
    vision_calibration_path: Path,
    disjoint_from: tuple[ScoredFrame, ...] = (),
) -> tuple[ScoredFrame, ...]:
    """Score only the requested role, checking evaluation against calibration metadata."""
    if role not in ("calibration", "evaluation"):
        raise ValueError("camera confidence roster role must be calibration or evaluation")
    if role == "evaluation" and not disjoint_from:
        raise ValueError("camera confidence evaluation requires scored calibration rows for overlap checks")

    roster_sha256 = plan.calibration_roster_sha256 if role == "calibration" else plan.evaluation_roster_sha256
    roster = ConfidenceRoster.model_validate_json(read_bound_bytes(roster_path, roster_sha256, f"{role} roster"))
    if roster.role != role:
        raise ValueError("camera confidence roster has a different role")
    index = VisionCaptureIndex.model_validate_json(
        read_bound_bytes(capture_index_path, roster.capture_index_sha256, f"{role} capture index")
    )
    development = DevelopmentInventory.model_validate_json(
        read_bound_bytes(
            development_inventory_path, plan.development_inventory_sha256, "development inventory",
        )
    )
    if (
        development.model_sha256 != plan.model_sha256
        or development.calibration_sha256 != plan.vision_calibration_sha256
    ):
        raise ValueError("development inventory uses a different model or vision calibration")
    vision_calibration = FrozenCalibration.model_validate_json(
        read_bound_bytes(vision_calibration_path, plan.vision_calibration_sha256, "vision calibration")
    )

    dependency_keys = ("event_id", "capture_sequence_id", "duplicate_group_id")
    excluded_frames = (*development.frames, *disjoint_from)
    excluded_dependencies = {
        key: {getattr(frame, key) for frame in excluded_frames} for key in dependency_keys
    }
    seen_record_ids = {frame.capture_record_id for frame in disjoint_from}
    seen_frame_digests = {frame.frame_sha256 for frame in excluded_frames}
    seen_rgb_digests = {
        digest for frame in excluded_frames for digest in (frame.native_rgb_sha256, frame.serving_rgb_sha256)
    }

    indexed = {capture.record_id: (name, capture) for name, capture in index.frames.items()}
    scope = (plan.jurisdiction, plan.basin_id, plan.station_id)
    expected_cameras = set(plan.camera_ids)
    roster_cameras: set[str] = set()
    dependency_events: dict[tuple[str, str], str] = {}
    for frame in roster.frames:
        if frame.capture_record_id not in indexed:
            raise ValueError(f"camera confidence capture is absent from the index: {frame.capture_record_id}")
        _, capture = indexed[frame.capture_record_id]
        if (
            (capture.jurisdiction, capture.basin_id, capture.station_id) != scope
            or capture.camera_id not in expected_cameras
        ):
            raise ValueError(f"camera confidence capture is outside the approved scope: {capture.record_id}")
        if capture.record_id in seen_record_ids or capture.frame_sha256 in seen_frame_digests:
            raise ValueError(f"camera confidence capture repeats a record or encoded image: {capture.record_id}")
        overlap = next(
            (key for key in dependency_keys if getattr(frame, key) in excluded_dependencies[key]), None,
        )
        if overlap is not None:
            raise ValueError(
                f"camera confidence capture has {overlap} overlap with development or calibration: "
                f"{capture.record_id}"
            )
        for key in ("capture_sequence_id", "duplicate_group_id"):
            if dependency_events.setdefault((key, getattr(frame, key)), frame.event_id) != frame.event_id:
                raise ValueError(f"camera confidence {key} spans multiple events: {capture.record_id}")
        seen_record_ids.add(capture.record_id)
        seen_frame_digests.add(capture.frame_sha256)
        roster_cameras.add(capture.camera_id)
    if roster_cameras != expected_cameras:
        raise ValueError("camera confidence roster does not cover every approved camera")

    root = data_root.resolve(strict=True)
    segmenter = OnnxSegmenter(
        model_path,
        conformal_qhat=None,
        mask_threshold=vision_calibration.mask_threshold,
        model_sha256=plan.model_sha256,
        cpu_threads=plan.cpu_threads,
    )
    segmenter.ensure_ready()
    scored: list[ScoredFrame] = []
    for frame in roster.frames:
        name, capture = indexed[frame.capture_record_id]
        data = read_capture(root, name, capture)
        with Image.open(BytesIO(data)) as image:
            native_digest = native_rgb_sha256(image.convert("RGB"))
        serving_digest = serving_rgb_sha256(data)
        rgb_digests = {native_digest, serving_digest}
        if not rgb_digests.isdisjoint(seen_rgb_digests):
            raise ValueError(f"camera confidence capture repeats native or serving RGB: {capture.record_id}")
        seen_rgb_digests.update(rgb_digests)
        result = segmenter.inspect_frame_bytes(data).result
        scored.append(ScoredFrame(
            **frame.model_dump(),
            camera_id=capture.camera_id,
            frame_sha256=capture.frame_sha256,
            native_rgb_sha256=native_digest,
            serving_rgb_sha256=serving_digest,
            water_probability=result.water_probability,
        ))
    return tuple(scored)
