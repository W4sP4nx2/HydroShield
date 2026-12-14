"""Pre-registered acceptance limits and measured evidence for a target camera release."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from hydroshield.camera_runtime import VisionRuntimeIdentity
from hydroshield.vision_capture import Identifier, VisionCaptureIndex
from hydroshield.vision_metrics import Sha256, UnitInterval


PositiveInt = Annotated[int, Field(gt=0)]
NonnegativeInt = Annotated[int, Field(ge=0)]
PositiveFinite = Annotated[float, Field(gt=0, allow_inf_nan=False)]
ProfileLabel = Annotated[str, Field(min_length=1, max_length=128, pattern=r"^\S(?:.*\S)?$")]


class TargetVisionLimits(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)

    boundary_tolerance_px: PositiveInt
    min_boundary_f1: UnitInterval
    min_dry_frames: PositiveInt
    max_dry_frame_false_positive_rate: UnitInterval
    max_mask_disagreement: UnitInterval
    max_p95_ms: PositiveFinite
    max_peak_rss_bytes: PositiveInt


class TargetVisionMeasurements(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)

    evaluated_frames: PositiveInt
    evaluated_groups: PositiveInt
    boundary_tolerance_px: PositiveInt
    boundary_f1: UnitInterval
    evaluated_dry_frames: NonnegativeInt
    dry_false_positive_frames: NonnegativeInt
    numeric_onnx_parity_passed: bool
    mask_disagreement: UnitInterval
    inference_requests: PositiveInt
    p95_ms: PositiveFinite
    peak_rss_bytes: PositiveInt

    @model_validator(mode="after")
    def check_denominators(self):
        if (
            self.evaluated_groups > self.evaluated_frames
            or self.evaluated_dry_frames > self.evaluated_frames
            or self.dry_false_positive_frames > self.evaluated_dry_frames
        ):
            raise ValueError("target test counts exceed their denominators")
        return self


class VisionTargetValidation(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)

    schema_version: Literal[2]
    evidence_class: Literal["target_site_grouped_onnx_test"]
    release_id: Identifier
    model_sha256: Sha256
    calibration_sha256: Sha256
    jurisdiction: Identifier
    basin_id: Identifier
    station_id: Identifier
    camera_ids: tuple[Identifier, ...] = Field(min_length=1)
    edge_profile: ProfileLabel
    measured_device: ProfileLabel
    runtime_identity: VisionRuntimeIdentity
    cpu_threads: PositiveInt
    max_concurrent_inferences: PositiveInt
    acceptance_contract_sha256: Sha256
    target_evaluation_sha256: Sha256
    onnx_parity_sha256: Sha256
    runtime_benchmark_sha256: Sha256
    limits: TargetVisionLimits
    measurements: TargetVisionMeasurements

    @model_validator(mode="after")
    def check_camera_ids(self):
        if len(set(self.camera_ids)) != len(self.camera_ids):
            raise ValueError("target camera IDs must be unique")
        return self

    def covers(self, index: VisionCaptureIndex) -> bool:
        scope = (self.jurisdiction, self.basin_id, self.station_id)
        return all(
            (capture.jurisdiction, capture.basin_id, capture.station_id) == scope
            and capture.camera_id in self.camera_ids
            for capture in index.frames.values()
        )

    def passed(self) -> bool:
        measured, limits = self.measurements, self.limits
        return (
            measured.boundary_tolerance_px == limits.boundary_tolerance_px
            and measured.boundary_f1 >= limits.min_boundary_f1
            and measured.evaluated_dry_frames >= limits.min_dry_frames
            and (
                measured.dry_false_positive_frames / measured.evaluated_dry_frames
                <= limits.max_dry_frame_false_positive_rate
            )
            and measured.numeric_onnx_parity_passed
            and measured.mask_disagreement <= limits.max_mask_disagreement
            and measured.p95_ms <= limits.max_p95_ms
            and measured.peak_rss_bytes <= limits.max_peak_rss_bytes
        )
