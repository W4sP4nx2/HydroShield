from __future__ import annotations

from collections.abc import Mapping
from dataclasses import asdict, dataclass
from datetime import timedelta
from enum import StrEnum
from typing import Any

import pandas as pd

from hydroshield.evidence_contract import (
    EvidenceReport,
    EvidenceSource,
    validate_evidence_frame,
    validate_policy_frame,
)


class StageStatus(StrEnum):
    PASS = "PASS"
    NEEDS_HUMAN_REVIEW = "NEEDS_HUMAN_REVIEW"
    SENSOR_DEGRADED = "SENSOR_DEGRADED"
    INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"
    INVALID = "INVALID"


class CaseKind(StrEnum):
    WATER_QUALITY_INCIDENT = "WATER_QUALITY_INCIDENT"
    FLOOD_CONTEXT = "FLOOD_CONTEXT"


@dataclass(frozen=True)
class CaseEnvelope:
    case_id: str
    case_kind: str
    basin_id: str
    jurisdiction: str
    station_id: str
    case_time_utc: str
    vision_context_status: str
    incident_evidence_status: str
    trigger_source_kinds: list[str]
    rag_eligible: bool
    review_required: bool
    claim_ceiling: str
    lab_evidence_present: bool
    evidence_record_ids: dict[str, list[str]]
    applicable_policy_ids: list[str]
    missing_streams: list[str]
    validation_reports: dict[str, dict[str, Any]]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _normalized_frames(
    streams: Mapping[EvidenceSource | str, pd.DataFrame],
) -> dict[EvidenceSource, pd.DataFrame]:
    normalized: dict[EvidenceSource, pd.DataFrame] = {}
    for source, frame in streams.items():
        key = EvidenceSource(source)
        if key in normalized:
            raise ValueError(f"duplicate evidence stream: {key.value}")
        normalized[key] = frame.copy()
    return normalized


def _scope_matches(
    frame: pd.DataFrame,
    basin_id: str,
    jurisdiction: str,
    station_id: str,
) -> bool:
    return bool(
        frame["basin_id"].astype(str).eq(basin_id).all()
        and frame["jurisdiction"].astype(str).eq(jurisdiction).all()
        and frame["station_id"].astype(str).eq(station_id).all()
    )


def _windowed_records(
    frame: pd.DataFrame,
    source: EvidenceSource,
    case_time: pd.Timestamp,
    window: timedelta,
) -> pd.DataFrame:
    observed = pd.to_datetime(
        frame["observed_at_utc"], format="mixed", utc=True, errors="coerce"
    )
    selected = observed.between(case_time - window, case_time)
    if source is EvidenceSource.LABORATORY:
        collected = pd.to_datetime(
            frame["collected_at_utc"], format="mixed", utc=True, errors="coerce"
        )
        reported = pd.to_datetime(
            frame["reported_at_utc"], format="mixed", utc=True, errors="coerce"
        )
        selected &= collected.le(reported) & reported.le(case_time)
    return frame.loc[selected]


def _stage_one_status(
    camera: pd.DataFrame | None,
    report: EvidenceReport | None,
    eligible_ids: set[str],
) -> StageStatus:
    if camera is None or camera.empty:
        return StageStatus.INSUFFICIENT_EVIDENCE
    if report is None or not report.ok:
        return StageStatus.INVALID
    if not eligible_ids:
        return StageStatus.INSUFFICIENT_EVIDENCE
    eligible = camera["record_id"].astype(str).isin(eligible_ids)
    decisions = set(camera.loc[eligible, "decision_status"].astype(str))
    if "SENSOR_DEGRADED" in decisions:
        return StageStatus.SENSOR_DEGRADED
    if "NEEDS_HUMAN_REVIEW" in decisions:
        return StageStatus.NEEDS_HUMAN_REVIEW
    return StageStatus.PASS


def _active_policy_ids(
    policies: pd.DataFrame,
    case_time: pd.Timestamp,
    basin_id: str,
    jurisdiction: str,
) -> list[str]:
    start = pd.to_datetime(policies["effective_from_utc"], utc=True, errors="coerce")
    if "effective_to_utc" in policies.columns:
        end = pd.to_datetime(policies["effective_to_utc"], utc=True, errors="coerce")
        active_end = end.isna() | (case_time <= end)
    else:
        active_end = pd.Series(True, index=policies.index)
    selected = (
        policies["basin_id"].astype(str).eq(basin_id)
        & policies["jurisdiction"].astype(str).eq(jurisdiction)
        & (start <= case_time)
        & active_end
    )
    return policies.loc[selected, "policy_id"].astype(str).tolist()


def assemble_case_envelope(
    *,
    case_id: str,
    case_kind: CaseKind | str = CaseKind.WATER_QUALITY_INCIDENT,
    basin_id: str,
    jurisdiction: str,
    station_id: str,
    case_time_utc: str,
    streams: Mapping[EvidenceSource | str, pd.DataFrame],
    policies: pd.DataFrame,
    trigger_record_ids: set[str] | frozenset[str] = frozenset(),
    window_minutes: int = 30,
) -> CaseEnvelope:
    """Join validated evidence references available at the case time."""
    if not all(
        value.strip() for value in (case_id, basin_id, jurisdiction, station_id)
    ):
        raise ValueError("case and scope identifiers must be non-empty")
    if window_minutes <= 0:
        raise ValueError("window_minutes must be positive")
    case_time = pd.Timestamp(case_time_utc)
    if case_time.tzinfo is None:
        raise ValueError("case_time_utc must include an explicit timezone")
    case_time = case_time.tz_convert("UTC")
    case_kind = CaseKind(case_kind)
    window = timedelta(minutes=window_minutes)

    frames = _normalized_frames(streams)
    reports = {
        source: validate_evidence_frame(frame, source)
        for source, frame in frames.items()
    }
    for source, frame in frames.items():
        if reports[source].ok and not _scope_matches(
            frame, basin_id, jurisdiction, station_id
        ):
            reports[source].add(
                "error",
                "scope_mismatch",
                "evidence scope must match the case basin, jurisdiction, and station",
            )

    primary_water_quality_sources = (
        EvidenceSource.IOT,
        EvidenceSource.SCADA,
        EvidenceSource.LABORATORY,
    )
    invalid_sources = [
        source for source, report in reports.items()
        if not report.ok
        and not (case_kind is CaseKind.WATER_QUALITY_INCIDENT and source is EvidenceSource.CAMERA)
    ]
    windowed_frames = {
        source: _windowed_records(frame, source, case_time, window)
        for source, frame in frames.items()
        if reports[source].ok
    }
    valid_windowed_ids = {
        source: set(
            frame.loc[frame["quality_status"].astype(str).eq("valid"), "record_id"].astype(str)
        )
        for source, frame in windowed_frames.items()
    }
    stage_one = _stage_one_status(
        frames.get(EvidenceSource.CAMERA),
        reports.get(EvidenceSource.CAMERA),
        valid_windowed_ids.get(EvidenceSource.CAMERA, set()),
    )
    if case_kind is CaseKind.WATER_QUALITY_INCIDENT:
        explicit_trigger_ids = set(trigger_record_ids)
        trigger_sources = sorted(
            {
                source
                for source in (EvidenceSource.IOT, EvidenceSource.SCADA)
                if valid_windowed_ids.get(source, set()).intersection(explicit_trigger_ids)
            }
            | {
                EvidenceSource.LABORATORY
                for frame in [frames.get(EvidenceSource.LABORATORY)]
                if frame is not None
                and reports[EvidenceSource.LABORATORY].ok
                and bool(
                    valid_windowed_ids.get(EvidenceSource.LABORATORY, set()).intersection(
                        set(
                            frame.loc[
                                frame["interpretation"].astype(str).eq("ABNORMAL"),
                                "record_id",
                            ].astype(str)
                        )
                    )
                )
            },
            key=lambda source: source.value,
        )
    else:
        trigger_sources = []
        if stage_one is StageStatus.PASS:
            trigger_sources.append(EvidenceSource.CAMERA)
        climate = frames.get(EvidenceSource.CLIMATE)
        if climate is not None and reports[EvidenceSource.CLIMATE].ok:
            climate_trigger_ids = set(
                climate.loc[
                    climate["event_status"].astype(str).eq("TRIGGERED"), "record_id"
                ].astype(str)
            )
            if valid_windowed_ids.get(EvidenceSource.CLIMATE, set()).intersection(
                climate_trigger_ids
            ):
                trigger_sources.append(EvidenceSource.CLIMATE)
        trigger_sources.sort(key=lambda source: source.value)

    if invalid_sources:
        incident_status = StageStatus.INVALID
    elif trigger_sources:
        incident_status = StageStatus.PASS
    else:
        incident_status = StageStatus.INSUFFICIENT_EVIDENCE

    policy_report = validate_policy_frame(policies)
    policy_ids = (
        _active_policy_ids(policies, case_time, basin_id, jurisdiction)
        if policy_report.ok
        else []
    )
    rag_eligible = bool(
        incident_status is StageStatus.PASS and policy_ids
    )
    evidence_ids = {
        source.value: frame["record_id"].astype(str).tolist()
        for source, frame in windowed_frames.items()
    }
    lab_present = bool(evidence_ids.get(EvidenceSource.LABORATORY.value))
    validation_reports = {
        source.value: report.to_dict() for source, report in reports.items()
    }
    validation_reports["policy"] = policy_report.to_dict()

    return CaseEnvelope(
        case_id=case_id,
        case_kind=case_kind.value,
        basin_id=basin_id,
        jurisdiction=jurisdiction,
        station_id=station_id,
        case_time_utc=case_time.isoformat().replace("+00:00", "Z"),
        vision_context_status=stage_one.value,
        incident_evidence_status=incident_status.value,
        trigger_source_kinds=[source.value for source in trigger_sources],
        rag_eligible=rag_eligible,
        review_required=not rag_eligible,
        claim_ceiling="RISK_SIGNAL_ONLY_HUMAN_AND_LAB_CONFIRMATION_REQUIRED",
        lab_evidence_present=lab_present,
        evidence_record_ids=evidence_ids,
        applicable_policy_ids=policy_ids,
        missing_streams=[
            source.value
            for source in (*primary_water_quality_sources, EvidenceSource.CLIMATE)
            if source not in frames
        ],
        validation_reports=validation_reports,
    )
