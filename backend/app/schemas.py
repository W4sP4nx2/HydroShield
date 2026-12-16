from __future__ import annotations

from collections.abc import Mapping
from datetime import date, datetime, timezone
from enum import StrEnum
import math
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from hydroshield.evaluation.pilot_cohort import (
    PilotCohortBinding,
    PilotCohortScope,
    bind_pilot_cohort,
)
from hydroshield.vision_capture import Identifier, VisionCapture
from hydroshield.vision_metrics import Sha256, VisionLockedTestMetrics
from hydroshield.vision_target import TargetVisionLimits, TargetVisionMeasurements


class Severity(StrEnum):
    NORMAL = "NORMAL"
    ADVISORY = "ADVISORY"
    WARNING = "WARNING"
    CRITICAL = "CRITICAL"


class OperatorAlertCard(BaseModel):
    model_config = ConfigDict(extra="forbid")

    severity: Severity
    summary: str = Field(min_length=1, max_length=500)
    cited_sop_ids: list[str] = Field(min_length=1)
    recommended_actions: list[str] = Field(min_length=1)


class EvidenceMatch(BaseModel):
    id: str
    score: float = Field(ge=-1.0, le=1.0)
    basin_id: str
    jurisdiction: str
    payload: dict[str, Any] = Field(default_factory=dict)


class EvidenceSearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query_text: str = Field(min_length=2, max_length=2_000)
    basin_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")
    jurisdiction: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")
    case_time_utc: datetime
    applicable_policy_ids: list[str] | None = Field(
        default=None, max_length=100
    )
    limit: int = Field(default=5, ge=1, le=20)

    @field_validator("case_time_utc")
    @classmethod
    def require_search_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            raise ValueError("case_time_utc must include a timezone")
        return value


class EvidenceSearchResponse(BaseModel):
    release_id: str
    matches: list[EvidenceMatch]
    count: int = Field(ge=0)


class EvidenceBriefExcerpt(BaseModel):
    chunk_id: str
    chunk_sha256: str
    text: str


class EvidenceBriefRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query_text: str = Field(min_length=2, max_length=2_000)
    basin_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")
    jurisdiction: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")
    case_time_utc: datetime
    applicable_policy_ids: list[str] | None = Field(default=None, max_length=100)
    limit: int = Field(default=5, ge=1, le=20)
    task: Literal["summary", "translation"] = "summary"
    language: str = Field(
        default="pt-BR", pattern=r"^[a-z]{2,3}(?:-[A-Za-z0-9]{2,8}){0,3}$"
    )
    evidence_receipt_sha256: str | None = Field(
        default=None, pattern=r"^[0-9a-f]{64}$"
    )

    @field_validator("case_time_utc")
    @classmethod
    def require_brief_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            raise ValueError("case_time_utc must include a timezone")
        return value


class EvidenceBriefResponse(BaseModel):
    release_id: str
    status: Literal["evidence_only", "formatted", "cache_hit"]
    task: Literal["summary", "translation"]
    language: str
    brief_text: str | None = None
    cited_chunk_ids: list[str] = Field(default_factory=list)
    evidence: list[EvidenceBriefExcerpt] = Field(default_factory=list)


class VisionConfidence(BaseModel):
    score_method: Literal["mean_top_pixel_decile"] = "mean_top_pixel_decile"
    mask_threshold: float = Field(ge=0.0, le=1.0)
    conformal_status: Literal["uncalibrated", "singleton", "abstained"]
    conformal_qhat: float | None = Field(default=None, ge=0.0, le=1.0)


class VisionMetricsResponse(BaseModel):
    release_id: str
    release_manifest_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    metrics: VisionLockedTestMetrics


class VisionTargetMetricsResponse(BaseModel):
    release_id: str
    release_manifest_sha256: Sha256
    measurements: TargetVisionMeasurements
    limits: TargetVisionLimits


class VisionResult(BaseModel):
    water_fraction: float = Field(ge=0.0, le=1.0)
    water_probability: float = Field(ge=0.0, le=1.0)
    conformal_set: list[Literal["water", "non_water"]]
    confidence: VisionConfidence | None = None
    shoreline_points: list[tuple[int, int]] = Field(default_factory=list)
    waterline_y_px: float | None = None
    water_level_delta_m: float | None = None
    water_level_delta_basis: Literal["synthetic_fixture"] | None = None
    frame_variance: float | None = Field(default=None, ge=0.0)
    blown_out_fraction: float | None = Field(default=None, ge=0.0, le=1.0)
    embedding: list[float] = Field(default_factory=list, exclude=True)


class AnalyzeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    frame_path: str
    station_id: Identifier | None = None
    basin_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")
    jurisdiction: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")
    case_time_utc: datetime
    reference_line_y_px: float | None = Field(default=None, ge=0.0, allow_inf_nan=False)
    meters_per_pixel: float | None = Field(default=None, gt=0.0, allow_inf_nan=False)

    @field_validator("frame_path")
    @classmethod
    def reject_non_local_paths(cls, value: str) -> str:
        if "://" in value or "\x00" in value:
            raise ValueError("frame_path must be a local path")
        return value

    @field_validator("case_time_utc")
    @classmethod
    def require_case_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            raise ValueError("case_time_utc must include a timezone")
        return value


class AnalyzeResponse(BaseModel):
    status: Literal["VERIFIED_ALERT", "NEEDS_HUMAN_REVIEW", "SENSOR_DEGRADED"]
    reason: str | None = None
    vision: VisionResult | None = None
    capture: VisionCapture | None = None
    nearest_visual_precedents: list[EvidenceMatch] = Field(default_factory=list)
    sop_evidence: list[EvidenceMatch] = Field(default_factory=list)
    alert_card: OperatorAlertCard | None = None


class SopIngestRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sop_id: str = Field(min_length=1, max_length=128)
    basin_id: str = Field(min_length=1, max_length=128)
    jurisdiction: str = Field(min_length=1, max_length=128)
    revision: str = Field(min_length=1, max_length=256)
    effective_from_utc: datetime
    effective_to_utc: datetime | None = None
    source_uri: str = Field(min_length=1, max_length=2_000)
    approved_by: str = Field(min_length=1, max_length=256)
    text: str = Field(min_length=1, max_length=20_000)
    allowed_actions: list[str] = Field(min_length=1, max_length=50)
    embedding: list[float] | None = Field(default=None, min_length=2, max_length=4096)

    @field_validator("allowed_actions")
    @classmethod
    def validate_actions(cls, values: list[str]) -> list[str]:
        cleaned = [value.strip() for value in values]
        if any(not value or len(value) > 500 for value in cleaned):
            raise ValueError("allowed_actions must contain 1-500 character strings")
        if len(cleaned) != len(set(cleaned)):
            raise ValueError("allowed_actions must be unique")
        return cleaned

    @field_validator("embedding")
    @classmethod
    def validate_optional_embedding(cls, values: list[float] | None) -> list[float] | None:
        if values is not None and any(not math.isfinite(value) for value in values):
            raise ValueError("embedding values must be finite")
        return values

    @model_validator(mode="after")
    def validate_policy_window(self):
        if self.effective_from_utc.tzinfo is None:
            raise ValueError("effective_from_utc must include a timezone")
        if self.effective_to_utc is not None:
            if self.effective_to_utc.tzinfo is None:
                raise ValueError("effective_to_utc must include a timezone")
            if self.effective_to_utc < self.effective_from_utc:
                raise ValueError("effective_to_utc cannot precede effective_from_utc")
        return self


class IncidentIngestRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    incident_id: str = Field(min_length=1, max_length=128)
    basin_id: str = Field(min_length=1, max_length=128)
    jurisdiction: str = Field(min_length=1, max_length=128)
    label: str = Field(min_length=1, max_length=128)
    embedding: list[float] = Field(min_length=2, max_length=4096)

    @field_validator("embedding")
    @classmethod
    def validate_embedding(cls, values: list[float]) -> list[float]:
        if any(not math.isfinite(value) for value in values):
            raise ValueError("embedding values must be finite")
        return values


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"
    service_status: Literal["READY", "NOT_READY"]
    analysis_enabled: bool
    release_id: str | None = None
    blockers: list[str] = Field(default_factory=list)
    model_configured: bool
    model_artifact_present: bool
    qdrant_path: str
    ollama_model: str
    ollama_enabled: bool = False
    authorization_configured: bool = False
    governed_writes_enabled: bool = False


class AuditRecordProposal(BaseModel):
    model_config = ConfigDict(extra="forbid")

    record_type: Literal["REVIEW_DISPOSITION", "CASE_STATUS", "EVIDENCE_NOTE"]
    status: Literal[
        "DRAFT",
        "NEEDS_HUMAN_REVIEW",
        "ACKNOWLEDGED",
        "HELD",
        "CLOSED",
    ]
    note: str = Field(min_length=1, max_length=500)
    evidence_ids: list[str] = Field(default_factory=list, max_length=100)

    @field_validator("evidence_ids")
    @classmethod
    def unique_evidence_ids(cls, values: list[str]) -> list[str]:
        cleaned = [value.strip() for value in values]
        if any(not value or len(value) > 128 for value in cleaned):
            raise ValueError("evidence_ids must contain 1-128 character strings")
        if len(cleaned) != len(set(cleaned)):
            raise ValueError("evidence_ids must be unique")
        return cleaned


class ReviewCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    review_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")
    basin_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")
    jurisdiction: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")
    summary: str = Field(min_length=1, max_length=500)
    proposed_record: AuditRecordProposal


class ReviewApprovalRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expires_in_seconds: int = Field(default=900, ge=60, le=3_600)


class ReviewApprovalResponse(BaseModel):
    receipt_id: str
    approval_receipt: str


class ReviewCommitRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    approval_receipt: str = Field(min_length=20, max_length=8_000)
    record: AuditRecordProposal


class BaseSourceRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    record_id: str = Field(min_length=1, max_length=128)
    source_kind: str
    basin_id: str = Field(min_length=1, max_length=128)
    jurisdiction: str = Field(min_length=1, max_length=128)
    station_id: str = Field(min_length=1, max_length=128)
    observed_at_utc: datetime
    source_revision: str = Field(min_length=1, max_length=256)
    quality_status: Literal["valid", "suspect", "invalid", "missing"]

    @field_validator("observed_at_utc")
    @classmethod
    def require_observation_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            raise ValueError("observed_at_utc must include a timezone")
        return value


class CameraSourceRecord(BaseSourceRecord):
    source_kind: Literal["camera"]
    camera_id: str = Field(min_length=1, max_length=128)
    frame_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    model_revision: str = Field(min_length=1, max_length=256)
    mask_artifact_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    decision_status: Literal["ACCEPTED", "NEEDS_HUMAN_REVIEW", "SENSOR_DEGRADED"]


class IoTSourceRecord(BaseSourceRecord):
    source_kind: Literal["iot"]
    sensor_id: str = Field(min_length=1, max_length=128)
    measurement_name: str = Field(min_length=1, max_length=128)
    value: float
    unit: str = Field(min_length=1, max_length=64)
    calibration_revision: str = Field(min_length=1, max_length=256)


class ScadaSourceRecord(BaseSourceRecord):
    source_kind: Literal["scada"]
    asset_id: str = Field(min_length=1, max_length=128)
    tag_name: str = Field(min_length=1, max_length=128)
    value: float | str | bool
    value_type: Literal["number", "string", "boolean"]
    unit: str = Field(min_length=1, max_length=64)
    historian_revision: str = Field(min_length=1, max_length=256)

    @model_validator(mode="after")
    def require_declared_value_type(self):
        if self.value_type == "number" and (
            isinstance(self.value, bool) or not isinstance(self.value, (int, float))
        ):
            raise ValueError("numeric SCADA value does not match value_type")
        if self.value_type == "boolean" and not isinstance(self.value, bool):
            raise ValueError("boolean SCADA value does not match value_type")
        if self.value_type == "string" and not isinstance(self.value, str):
            raise ValueError("string SCADA value does not match value_type")
        return self


class ClimateSourceRecord(BaseSourceRecord):
    source_kind: Literal["climate"]
    provider: str = Field(min_length=1, max_length=128)
    variable: str = Field(min_length=1, max_length=128)
    value: float
    unit: str = Field(min_length=1, max_length=64)
    dataset_revision: str = Field(min_length=1, max_length=256)
    event_status: Literal["NORMAL", "TRIGGERED", "INDETERMINATE"]
    decision_basis: str = Field(min_length=1, max_length=256)


class LaboratorySourceRecord(BaseSourceRecord):
    source_kind: Literal["laboratory"]
    sample_id: str = Field(min_length=1, max_length=128)
    laboratory_id: str = Field(min_length=1, max_length=128)
    analyte: str = Field(min_length=1, max_length=128)
    result_value: float
    result_unit: str = Field(min_length=1, max_length=64)
    method_id: str = Field(min_length=1, max_length=256)
    detection_limit: float = Field(ge=0.0)
    qualifier: str = Field(min_length=1, max_length=64)
    interpretation: Literal["NORMAL", "ABNORMAL", "INCONCLUSIVE"]
    decision_basis: str = Field(min_length=1, max_length=256)
    collected_at_utc: datetime
    reported_at_utc: datetime

    @field_validator("collected_at_utc", "reported_at_utc")
    @classmethod
    def require_laboratory_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            raise ValueError("laboratory timestamps must include a timezone")
        return value

    @model_validator(mode="after")
    def require_laboratory_time_order(self):
        if self.reported_at_utc < self.collected_at_utc:
            raise ValueError("reported_at_utc cannot precede collected_at_utc")
        return self


EvidenceSourceRecord = Annotated[
    CameraSourceRecord
    | IoTSourceRecord
    | ScadaSourceRecord
    | ClimateSourceRecord
    | LaboratorySourceRecord,
    Field(discriminator="source_kind"),
]


class CaseEvaluateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    case_id: str = Field(min_length=1, max_length=128)
    case_kind: Literal["WATER_QUALITY_INCIDENT", "FLOOD_CONTEXT"] = (
        "WATER_QUALITY_INCIDENT"
    )
    basin_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")
    jurisdiction: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")
    station_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")
    case_time_utc: datetime
    records: list[EvidenceSourceRecord] = Field(min_length=1, max_length=10_000)
    window_minutes: int = Field(default=30, ge=1, le=1_440)

    @field_validator("case_time_utc")
    @classmethod
    def require_case_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            raise ValueError("case_time_utc must include a timezone")
        return value

    @model_validator(mode="after")
    def require_unique_record_ids(self):
        identifiers = [record.record_id for record in self.records]
        if len(identifiers) != len(set(identifiers)):
            raise ValueError("record_id values must be unique within a case")
        return self


class CaseEvaluateResponse(BaseModel):
    status: Literal["EVIDENCE_ACCEPTED", "NEEDS_HUMAN_REVIEW"]
    release_id: str
    case: dict[str, Any]


class PilotCaseOutcome(BaseModel):
    model_config = ConfigDict(extra="forbid")

    case_id: str = Field(min_length=1, max_length=128)
    station_id: str = Field(min_length=1, max_length=128)
    anomaly_onset_utc: datetime
    acknowledged_at_utc: datetime | None = None

    @model_validator(mode="after")
    def require_timezone_and_order(self):
        if self.anomaly_onset_utc.tzinfo is None:
            raise ValueError("anomaly_onset_utc must include a timezone")
        if self.acknowledged_at_utc is not None:
            if self.acknowledged_at_utc.tzinfo is None:
                raise ValueError("acknowledged_at_utc must include a timezone")
            if self.acknowledged_at_utc < self.anomaly_onset_utc:
                raise ValueError("acknowledgement cannot precede anomaly onset")
        return self


class PilotReviewOutcome(BaseModel):
    model_config = ConfigDict(extra="forbid")

    review_id: str = Field(min_length=1, max_length=128)
    station_id: str = Field(min_length=1, max_length=128)
    observed_at_utc: datetime
    reference_requires_review: bool

    @field_validator("observed_at_utc")
    @classmethod
    def require_review_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            raise ValueError("observed_at_utc must include a timezone")
        return value


class EligibleStationDay(BaseModel):
    model_config = ConfigDict(extra="forbid")

    station_id: str = Field(min_length=1, max_length=128)
    date_utc: date


class PilotMetricsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cases: list[PilotCaseOutcome]
    reviews: list[PilotReviewOutcome]
    eligible_station_days: list[EligibleStationDay] = Field(min_length=1)
    missed_event_count: int = Field(default=0, ge=0)
    acknowledgement_window_minutes: int | None = Field(default=None, gt=0, strict=True)
    observation_end_utc: datetime | None = None
    cohort_scope: PilotCohortScope | None = None

    @model_validator(mode="before")
    @classmethod
    def require_explicit_missed_events(cls, values: Any) -> Any:
        if (
            isinstance(values, Mapping)
            and values.get("acknowledgement_window_minutes") is not None
            and type(values.get("missed_event_count")) is not int
        ):
            raise ValueError("fixed-horizon reports require an explicit missed_event_count integer")
        return values

    @model_validator(mode="after")
    def require_unique_evaluation_keys(self):
        case_ids = [case.case_id for case in self.cases]
        if len(case_ids) != len(set(case_ids)):
            raise ValueError("case_id values must be unique")
        station_days = [
            (item.station_id, item.date_utc) for item in self.eligible_station_days
        ]
        if len(station_days) != len(set(station_days)):
            raise ValueError("eligible station-days must be unique")
        if (self.acknowledgement_window_minutes is None) != (
            self.observation_end_utc is None
        ):
            raise ValueError("the acknowledgement window and observation end are required together")
        if self.cohort_scope is not None and self.observation_end_utc is None:
            raise ValueError("a pilot cohort scope requires a fixed follow-up horizon and cutoff")
        if self.observation_end_utc is not None:
            if self.observation_end_utc.utcoffset() is None:
                raise ValueError("observation_end_utc must include a timezone")
            eligible = set(station_days)
            for case in self.cases:
                onset_day = case.anomaly_onset_utc.astimezone(timezone.utc).date()
                if (case.station_id, onset_day) not in eligible:
                    raise ValueError("a case falls outside the eligible station-days")
                if case.anomaly_onset_utc > self.observation_end_utc or (
                    case.acknowledged_at_utc is not None
                    and case.acknowledged_at_utc > self.observation_end_utc
                ):
                    raise ValueError("case timestamps cannot follow the observation end")
            for review in self.reviews:
                review_day = review.observed_at_utc.astimezone(timezone.utc).date()
                if (review.station_id, review_day) not in eligible:
                    raise ValueError("a review falls outside the eligible station-days")
                if review.observed_at_utc > self.observation_end_utc:
                    raise ValueError("review timestamps cannot follow the observation end")
        return self

    def cohort_binding(self) -> PilotCohortBinding | None:
        if self.cohort_scope is None or self.observation_end_utc is None:
            return None
        return bind_pilot_cohort(
            self.cohort_scope,
            cases=((case.case_id, case.station_id, case.anomaly_onset_utc) for case in self.cases),
            station_days=((item.station_id, item.date_utc) for item in self.eligible_station_days),
            observation_end_utc=self.observation_end_utc,
        )


class PilotMetricValues(BaseModel):
    acknowledgement: dict[str, Any]
    review_burden: dict[str, Any]
    missed_event_count: int


class PilotMetricsResponse(PilotMetricValues):
    metric_contract_version: Literal["1.0", "1.1"] = "1.0"


class BoundPilotMetricsResponse(PilotMetricValues):
    metric_contract_version: Literal["1.2"] = "1.2"
    cohort_binding: PilotCohortBinding


def resolve_frame_path(frame_path: str, data_root: Path) -> Path:
    data_root = data_root.resolve()
    candidate = Path(frame_path)
    resolved = (candidate if candidate.is_absolute() else data_root / candidate).resolve()
    if not resolved.is_relative_to(data_root):
        raise ValueError("frame_path must stay inside HYDROSHIELD_DATA_ROOT")
    if not resolved.is_file():
        raise ValueError("frame_path does not exist or is not a file")
    return resolved
