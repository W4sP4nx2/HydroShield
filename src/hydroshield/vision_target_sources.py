"""Build a target release receipt from its four exact measurement sources."""

from collections.abc import Mapping
from hashlib import sha256
from math import isclose
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, model_validator

from hydroshield.camera_runtime import VisionRuntimeIdentity
from hydroshield.evaluation.onnx_parity import COMPACT_REPORT_KEYS
from hydroshield.vision_capture import Identifier
from hydroshield.vision_metrics import Sha256, UnitInterval
from hydroshield.vision_target import (
    NonnegativeInt,
    PositiveFinite,
    PositiveInt,
    ProfileLabel,
    TargetVisionLimits,
    TargetVisionMeasurements,
    VisionTargetValidation,
)


TARGET_SOURCE_ROLES = (
    "vision_target_acceptance_contract",
    "vision_target_evaluation",
    "vision_onnx_parity",
    "vision_target_runtime_benchmark",
)

NonnegativeFinite = Annotated[FiniteFloat, Field(ge=0)]


class TargetSource(BaseModel):
    model_config = ConfigDict(strict=True, frozen=True, extra="forbid")

    schema_version: Literal[1]
    model_sha256: Sha256
    calibration_sha256: Sha256


class TargetVisionApproval(TargetSource):
    schema_version: Literal[2]
    evidence_class: Literal["target_vision_acceptance_contract"]
    release_id: Identifier
    authority_reference: Identifier
    jurisdiction: Identifier
    basin_id: Identifier
    station_id: Identifier
    camera_ids: tuple[Identifier, ...] = Field(min_length=1)
    holdout_sha256: Sha256
    benchmark_capture_index_sha256: Sha256
    onnx_parity_sha256: Sha256
    edge_profile: ProfileLabel
    measured_device: ProfileLabel
    cpu_threads: PositiveInt
    max_concurrent_inferences: PositiveInt
    limits: TargetVisionLimits

    @model_validator(mode="after")
    def check_camera_ids(self):
        if len(set(self.camera_ids)) != len(self.camera_ids):
            raise ValueError("target camera IDs must be unique")
        return self


class TargetEvaluationEvidence(TargetSource):
    schema_version: Literal[2]
    evidence_class: Literal["target_site_grouped_onnx_test"]
    acceptance_contract_sha256: Sha256
    holdout_sha256: Sha256
    development_inventory_sha256: Sha256
    development_inventory_schema_version: Literal[2]
    evaluated_frames: PositiveInt
    evaluated_groups: PositiveInt
    boundary_tolerance_px: PositiveInt
    boundary_f1: UnitInterval
    evaluated_dry_frames: NonnegativeInt
    dry_false_positive_frames: NonnegativeInt

    @model_validator(mode="after")
    def check_support(self):
        if (
            self.evaluated_groups > self.evaluated_frames
            or self.evaluated_dry_frames > self.evaluated_frames
            or self.dry_false_positive_frames > self.evaluated_dry_frames
        ):
            raise ValueError("target evaluation counts exceed their denominators")
        return self


class TargetRuntimeEvidence(TargetSource):
    schema_version: Literal[2]
    evidence_class: Literal["target_camera_inference_runtime"]
    runtime_identity: VisionRuntimeIdentity
    acceptance_contract_sha256: Sha256
    capture_index_sha256: Sha256
    edge_profile: ProfileLabel
    measured_device: ProfileLabel
    cpu_threads: PositiveInt
    max_concurrent_inferences: PositiveInt
    inference_requests: PositiveInt
    p95_ms: PositiveFinite
    peak_rss_bytes: PositiveInt


class FrozenCalibration(BaseModel):
    """Read the serving threshold from the same signed calibration bytes."""

    model_config = ConfigDict(strict=True, frozen=True, extra="ignore")

    schema_version: Literal[1]
    status: Literal["frozen"]
    mask_threshold: UnitInterval
    conformal_qhat: UnitInterval


class ParityOutput(BaseModel):
    model_config = ConfigDict(strict=True, frozen=True, extra="ignore")

    name: Literal["logits", "embedding"]
    shape: tuple[PositiveInt, ...] = Field(min_length=1)
    max_absolute_delta: NonnegativeFinite
    mean_absolute_delta: NonnegativeFinite
    allclose: bool


class NumericParity(BaseModel):
    model_config = ConfigDict(strict=True, frozen=True, extra="ignore")

    passed: bool
    absolute_tolerance: NonnegativeFinite
    relative_tolerance: NonnegativeFinite
    outputs: tuple[ParityOutput, ParityOutput]

    @model_validator(mode="after")
    def check_outputs(self):
        if {output.name for output in self.outputs} != {"logits", "embedding"} or (
            self.passed != all(output.allclose for output in self.outputs)
        ):
            raise ValueError("ONNX numeric parity does not match the checked outputs")
        return self


class ParityProbe(BaseModel):
    model_config = ConfigDict(strict=True, frozen=True, extra="ignore")

    pixel_count: PositiveInt
    different_mask_pixels: NonnegativeInt
    mask_disagreement_fraction: UnitInterval
    output_parity: NumericParity
    passed: bool

    @model_validator(mode="after")
    def check_mask_counts(self):
        if self.different_mask_pixels > self.pixel_count or not isclose(
            self.mask_disagreement_fraction,
            self.different_mask_pixels / self.pixel_count,
            rel_tol=0,
            abs_tol=1e-12,
        ):
            raise ValueError("ONNX mask parity does not match its pixel counts")
        return self


class ParitySample(ParityProbe):
    sample_id: Identifier
    image_sha256: Sha256
    group_id: Identifier
    compact_export: ParityProbe | None = None
    int16_export: ParityProbe | None = None


class CompactExport(BaseModel):
    model_config = ConfigDict(strict=True, frozen=True, extra="ignore")

    status: Literal["PASS", "FAIL", "UNAVAILABLE"]
    onnx_sha256: Sha256 | None = None
    file: str | None = None
    model_bytes: PositiveInt | None = None


class PretestParity(BaseModel):
    """Read the measured fields emitted by verify_segformer_export."""

    model_config = ConfigDict(strict=True, frozen=True, extra="ignore")

    schema_version: Literal[1]
    phase: Literal["before_locked_test"]
    status: Literal["PASS", "FAIL"]
    artifact_manifest_sha256: Sha256
    checkpoint_sha256: Sha256
    source_manifest_sha256: Sha256
    onnx_sha256: Sha256
    mask_threshold: UnitInterval
    mask_disagreement_fraction_limit: UnitInterval
    calibration_sample_count: PositiveInt
    compact_export: CompactExport | None = None
    int16_export: CompactExport | None = None
    samples: tuple[ParitySample, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def check_samples(self):
        if (
            len(self.samples) != self.calibration_sample_count
            or len({row.sample_id for row in self.samples}) != len(self.samples)
            or len({row.group_id for row in self.samples}) != len(self.samples)
            or len({row.image_sha256 for row in self.samples}) != len(self.samples)
        ):
            raise ValueError("ONNX parity does not have distinct calibration samples")
        return self

    def summarize(self, model_sha256: str, mask_threshold: float) -> tuple[bool, float]:
        if self.mask_threshold != mask_threshold:
            raise ValueError("ONNX parity uses a different mask threshold")
        fp32 = self._summarize_probes(self.samples, self.status)
        if model_sha256 == self.onnx_sha256:
            return fp32
        selected = [
            key for key in COMPACT_REPORT_KEYS.values()
            if (entry := getattr(self, key)) is not None and entry.onnx_sha256 == model_sha256
        ]
        if len(selected) != 1 or not fp32[0]:
            raise ValueError("ONNX parity does not identify the selected model")
        key = selected[0]
        probes = tuple(getattr(sample, key) for sample in self.samples)
        if any(probe is None for probe in probes):
            raise ValueError("ONNX parity probes are missing for the selected model")
        return self._summarize_probes(probes, getattr(self, key).status)

    def _summarize_probes(
        self, probes: tuple[ParityProbe, ...], status: str,
    ) -> tuple[bool, float]:
        for probe in probes:
            expected_pass = (
                probe.output_parity.passed
                and probe.mask_disagreement_fraction <= self.mask_disagreement_fraction_limit
            )
            if probe.passed != expected_pass:
                raise ValueError("ONNX parity verdict disagrees with the measured probe")
        if status == "PASS" and not all(probe.passed for probe in probes):
            raise ValueError("ONNX parity verdict disagrees with its calibration samples")
        return status == "PASS", max(probe.mask_disagreement_fraction for probe in probes)


def assemble_target_validation(sources: Mapping[str, bytes]) -> VisionTargetValidation:
    """Derive the signed summary from the same exact bytes the owner reviews."""
    approval_data, evaluation_data, parity_data, runtime_data = (
        sources[role] for role in TARGET_SOURCE_ROLES
    )
    approval = TargetVisionApproval.model_validate_json(approval_data)
    evaluation = TargetEvaluationEvidence.model_validate_json(evaluation_data)
    runtime = TargetRuntimeEvidence.model_validate_json(runtime_data)
    calibration_data = sources["vision_calibration"]
    calibration = FrozenCalibration.model_validate_json(calibration_data)
    contract_sha256 = sha256(approval_data).hexdigest()
    if sha256(calibration_data).hexdigest() != approval.calibration_sha256:
        raise ValueError("target acceptance uses a different frozen calibration")
    parity_sha256 = sha256(parity_data).hexdigest()
    if parity_sha256 != approval.onnx_parity_sha256:
        raise ValueError("target acceptance uses a different pre-test ONNX parity report")
    for measured in (evaluation, runtime):
        if (
            measured.acceptance_contract_sha256 != contract_sha256
            or measured.model_sha256 != approval.model_sha256
            or measured.calibration_sha256 != approval.calibration_sha256
        ):
            raise ValueError("target measurement does not match the approved inputs")
    if evaluation.holdout_sha256 != approval.holdout_sha256:
        raise ValueError("target evaluation uses a different holdout")
    if (
        runtime.capture_index_sha256 != approval.benchmark_capture_index_sha256
        or runtime.edge_profile != approval.edge_profile
        or runtime.measured_device != approval.measured_device
        or runtime.cpu_threads != approval.cpu_threads
        or runtime.max_concurrent_inferences != approval.max_concurrent_inferences
    ):
        raise ValueError("target benchmark uses a different capture roster or runtime profile")

    parity = PretestParity.model_validate_json(parity_data)
    parity_passed, disagreement = parity.summarize(approval.model_sha256, calibration.mask_threshold)
    return VisionTargetValidation(
        schema_version=2,
        evidence_class="target_site_grouped_onnx_test",
        release_id=approval.release_id,
        model_sha256=approval.model_sha256,
        calibration_sha256=approval.calibration_sha256,
        jurisdiction=approval.jurisdiction,
        basin_id=approval.basin_id,
        station_id=approval.station_id,
        camera_ids=approval.camera_ids,
        edge_profile=approval.edge_profile,
        measured_device=approval.measured_device,
        runtime_identity=runtime.runtime_identity,
        cpu_threads=approval.cpu_threads,
        max_concurrent_inferences=approval.max_concurrent_inferences,
        acceptance_contract_sha256=contract_sha256,
        target_evaluation_sha256=sha256(evaluation_data).hexdigest(),
        onnx_parity_sha256=parity_sha256,
        runtime_benchmark_sha256=sha256(runtime_data).hexdigest(),
        limits=approval.limits,
        measurements=TargetVisionMeasurements(
            evaluated_frames=evaluation.evaluated_frames,
            evaluated_groups=evaluation.evaluated_groups,
            boundary_tolerance_px=evaluation.boundary_tolerance_px,
            boundary_f1=evaluation.boundary_f1,
            evaluated_dry_frames=evaluation.evaluated_dry_frames,
            dry_false_positive_frames=evaluation.dry_false_positive_frames,
            numeric_onnx_parity_passed=parity_passed,
            mask_disagreement=disagreement,
            inference_requests=runtime.inference_requests,
            p95_ms=runtime.p95_ms,
            peak_rss_bytes=runtime.peak_rss_bytes,
        ),
    )
