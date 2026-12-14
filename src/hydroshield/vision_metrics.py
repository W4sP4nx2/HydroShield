"""Aggregate metrics for one grouped vision checkpoint evaluation."""

from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator


UnitInterval = Annotated[float, Field(ge=0.0, le=1.0)]
Sha256 = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
TargetStatus = Literal["MET", "MISSED", "UNAVAILABLE"]

WATER_QUALITY_TARGETS = (
    ("water_iou", "Water IoU", 0.82),
    ("water_dice", "Water pixel F1", 0.85),
    ("water_precision", "Water precision", 0.80),
    ("water_recall", "Water recall", 0.85),
)
MAX_GRAPH_P95_MS = 100
MAX_PROCESS_RSS_BYTES = 450_000_000
MAX_ONNX_MODEL_BYTES = 8_000_000


class VisionLockedTestMetrics(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal[1] = 1
    evaluation_scope: Literal["public_camera_grouped_checkpoint_test", "public_camera_grouped_onnx_test"]
    model_sha256: Sha256
    checkpoint_sha256: Sha256
    source_manifest_sha256: Sha256
    locked_report_sha256: Sha256
    training_receipt_generated_at_utc: AwareDatetime | None = None
    mask_threshold: UnitInterval
    test_samples: int = Field(ge=1)
    test_groups: int = Field(ge=1)
    water_iou: UnitInterval | None
    water_dice: UnitInterval | None
    water_precision: UnitInterval | None
    water_recall: UnitInterval | None
    mean_boundary_f1: UnitInterval | None
    mean_expected_calibration_error: UnitInterval | None
    mean_brier_score: UnitInterval | None

    @model_validator(mode="after")
    def check_group_count(self):
        if self.test_groups > self.test_samples:
            raise ValueError("test group count exceeds test sample count")
        return self


def candidate_target_checks(
    metrics: VisionLockedTestMetrics, *, warm_p95_ms: float,
    peak_process_rss_bytes: int, model_bytes: int,
) -> dict[str, TargetStatus]:
    checks: dict[str, TargetStatus] = {}
    for key, _, threshold in WATER_QUALITY_TARGETS:
        value = getattr(metrics, key)
        if value is None:
            checks[key] = "UNAVAILABLE"
        else:
            checks[key] = "MET" if value > threshold else "MISSED"
    checks.update(
        warm_p95_ms="MET" if warm_p95_ms < MAX_GRAPH_P95_MS else "MISSED",
        peak_process_rss_bytes="MET" if peak_process_rss_bytes < MAX_PROCESS_RSS_BYTES else "MISSED",
        model_bytes="MET" if model_bytes < MAX_ONNX_MODEL_BYTES else "MISSED",
    )
    return checks
