from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

import numpy as np
import pandas as pd


class EvidenceSource(StrEnum):
    CAMERA = "camera"
    IOT = "iot"
    SCADA = "scada"
    CLIMATE = "climate"
    LABORATORY = "laboratory"


BASE_COLUMNS = (
    "record_id",
    "source_kind",
    "basin_id",
    "jurisdiction",
    "station_id",
    "observed_at_utc",
    "source_revision",
    "quality_status",
)

SOURCE_REQUIRED_COLUMNS: dict[EvidenceSource, tuple[str, ...]] = {
    EvidenceSource.CAMERA: (
        "camera_id",
        "frame_sha256",
        "model_revision",
        "mask_artifact_sha256",
        "decision_status",
    ),
    EvidenceSource.IOT: (
        "sensor_id",
        "measurement_name",
        "value",
        "unit",
        "calibration_revision",
    ),
    EvidenceSource.SCADA: (
        "asset_id",
        "tag_name",
        "value",
        "value_type",
        "unit",
        "historian_revision",
    ),
    EvidenceSource.CLIMATE: (
        "provider",
        "variable",
        "value",
        "unit",
        "dataset_revision",
        "event_status",
        "decision_basis",
    ),
    EvidenceSource.LABORATORY: (
        "sample_id",
        "laboratory_id",
        "analyte",
        "result_value",
        "result_unit",
        "method_id",
        "detection_limit",
        "qualifier",
        "interpretation",
        "decision_basis",
        "collected_at_utc",
        "reported_at_utc",
    ),
}

POLICY_REQUIRED_COLUMNS = (
    "policy_id",
    "basin_id",
    "jurisdiction",
    "revision",
    "effective_from_utc",
    "content_sha256",
    "source_uri",
    "approved_by",
    "allowed_actions_json",
)

QUALITY_STATUSES = frozenset({"valid", "suspect", "invalid", "missing"})
CAMERA_DECISIONS = frozenset({"ACCEPTED", "NEEDS_HUMAN_REVIEW", "SENSOR_DEGRADED"})
CLIMATE_EVENT_STATUSES = frozenset({"NORMAL", "TRIGGERED", "INDETERMINATE"})
LAB_INTERPRETATIONS = frozenset({"NORMAL", "ABNORMAL", "INCONCLUSIVE"})
SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")
TIMEZONE_PATTERN = re.compile(r"(?:Z|[+-]\d{2}:\d{2})$")


@dataclass(frozen=True)
class EvidenceIssue:
    severity: str
    code: str
    message: str
    rows: tuple[int, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "severity": self.severity,
            "code": self.code,
            "message": self.message,
            "rows": list(self.rows),
        }


@dataclass
class EvidenceReport:
    source: str
    checked_rows: int
    issues: list[EvidenceIssue] = field(default_factory=list)

    @property
    def errors(self) -> list[EvidenceIssue]:
        return [issue for issue in self.issues if issue.severity == "error"]

    @property
    def ok(self) -> bool:
        return not self.errors

    def add(
        self,
        severity: str,
        code: str,
        message: str,
        rows: list[int] | tuple[int, ...] = (),
    ) -> None:
        self.issues.append(
            EvidenceIssue(severity, code, message, tuple(int(row) for row in rows))
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "checked_rows": self.checked_rows,
            "ok": self.ok,
            "error_count": len(self.errors),
            "issues": [issue.to_dict() for issue in self.issues],
        }


def required_columns(source: EvidenceSource) -> tuple[str, ...]:
    return (*BASE_COLUMNS, *SOURCE_REQUIRED_COLUMNS[source])


def _blank_rows(frame: pd.DataFrame, column: str) -> list[int]:
    values = frame[column]
    blank = values.isna() | values.astype(str).str.strip().eq("")
    return frame.index[blank].astype(int).tolist()


def _validate_utc_column(
    frame: pd.DataFrame,
    column: str,
    report: EvidenceReport,
    *,
    allow_blank: bool = False,
) -> None:
    invalid: list[int] = []
    for index, value in frame[column].items():
        text = str(value).strip()
        if allow_blank and (pd.isna(value) or not text):
            continue
        if not TIMEZONE_PATTERN.search(text):
            invalid.append(int(index))
            continue
        try:
            pd.to_datetime(text, utc=True, errors="raise")
        except (TypeError, ValueError):
            invalid.append(int(index))
    if invalid:
        report.add(
            "error",
            f"invalid_{column}",
            f"{column} must be an ISO-8601 timestamp with Z or an explicit offset",
            invalid,
        )


def _validate_numeric(
    frame: pd.DataFrame,
    column: str,
    report: EvidenceReport,
) -> None:
    values = pd.to_numeric(frame[column], errors="coerce").to_numpy(dtype=float)
    invalid = frame.index[~np.isfinite(values)].astype(int).tolist()
    if invalid:
        report.add(
            "error",
            f"invalid_numeric_{column}",
            f"{column} must contain finite numeric values",
            invalid,
        )


def validate_evidence_frame(
    frame: pd.DataFrame,
    source: EvidenceSource | str,
) -> EvidenceReport:
    source = EvidenceSource(source)
    report = EvidenceReport(source=source.value, checked_rows=len(frame))
    if frame.empty:
        report.add("error", "empty_source", f"{source.value} contains no rows")
        return report

    expected = required_columns(source)
    missing_columns = sorted(set(expected) - set(frame.columns))
    if missing_columns:
        report.add(
            "error",
            "missing_columns",
            f"missing required {source.value} columns: {missing_columns}",
        )
        return report

    for column in expected:
        blank_rows = _blank_rows(frame, column)
        if blank_rows:
            report.add(
                "error",
                f"blank_{column}",
                f"required column {column!r} contains blank values",
                blank_rows,
            )

    wrong_source = (
        frame.index[frame["source_kind"].astype(str).ne(source.value)]
        .astype(int)
        .tolist()
    )
    if wrong_source:
        report.add(
            "error",
            "mixed_source_kind",
            "one evidence frame may contain exactly one declared source kind",
            wrong_source,
        )

    duplicates = (
        frame.index[frame["record_id"].astype(str).duplicated(keep=False)]
        .astype(int)
        .tolist()
    )
    if duplicates:
        report.add(
            "error",
            "duplicate_record_id",
            "record_id values must be unique within a source frame",
            duplicates,
        )

    _validate_utc_column(frame, "observed_at_utc", report)
    invalid_quality = (
        frame.index[~frame["quality_status"].astype(str).isin(QUALITY_STATUSES)]
        .astype(int)
        .tolist()
    )
    if invalid_quality:
        report.add(
            "error",
            "invalid_quality_status",
            f"quality_status must be one of {sorted(QUALITY_STATUSES)}",
            invalid_quality,
        )

    _validate_source_values(frame, source, report)
    return report


def _validate_source_values(
    frame: pd.DataFrame,
    source: EvidenceSource,
    report: EvidenceReport,
) -> None:
    if source is EvidenceSource.CAMERA:
        for column in ("frame_sha256", "mask_artifact_sha256"):
            invalid = (
                frame.index[~frame[column].astype(str).str.fullmatch(SHA256_PATTERN)]
                .astype(int)
                .tolist()
            )
            if invalid:
                report.add(
                    "error",
                    f"invalid_{column}",
                    f"{column} must be a lowercase SHA-256 digest",
                    invalid,
                )
        invalid_decisions = (
            frame.index[~frame["decision_status"].astype(str).isin(CAMERA_DECISIONS)]
            .astype(int)
            .tolist()
        )
        if invalid_decisions:
            report.add(
                "error",
                "invalid_decision_status",
                f"decision_status must be one of {sorted(CAMERA_DECISIONS)}",
                invalid_decisions,
            )
    elif source is EvidenceSource.SCADA:
        allowed_types = {"number", "string", "boolean"}
        invalid_types = (
            frame.index[~frame["value_type"].astype(str).isin(allowed_types)]
            .astype(int)
            .tolist()
        )
        if invalid_types:
            report.add(
                "error",
                "invalid_value_type",
                f"SCADA value_type must be one of {sorted(allowed_types)}",
                invalid_types,
            )
        numeric_rows = frame["value_type"].astype(str).eq("number")
        if numeric_rows.any():
            _validate_numeric(frame.loc[numeric_rows], "value", report)
    elif source is EvidenceSource.IOT:
        _validate_numeric(frame, "value", report)
    elif source is EvidenceSource.CLIMATE:
        _validate_numeric(frame, "value", report)
        invalid = frame.index[
            ~frame["event_status"].astype(str).isin(CLIMATE_EVENT_STATUSES)
        ].astype(int).tolist()
        if invalid:
            report.add(
                "error",
                "invalid_event_status",
                f"event_status must be one of {sorted(CLIMATE_EVENT_STATUSES)}",
                invalid,
            )
    elif source is EvidenceSource.LABORATORY:
        _validate_numeric(frame, "result_value", report)
        _validate_numeric(frame, "detection_limit", report)
        _validate_utc_column(frame, "collected_at_utc", report)
        _validate_utc_column(frame, "reported_at_utc", report)
        invalid = frame.index[
            ~frame["interpretation"].astype(str).isin(LAB_INTERPRETATIONS)
        ].astype(int).tolist()
        if invalid:
            report.add(
                "error",
                "invalid_interpretation",
                f"interpretation must be one of {sorted(LAB_INTERPRETATIONS)}",
                invalid,
            )


def validate_policy_frame(frame: pd.DataFrame) -> EvidenceReport:
    report = EvidenceReport(source="policy", checked_rows=len(frame))
    if frame.empty:
        report.add("error", "empty_policy", "policy table contains no rows")
        return report
    missing_columns = sorted(set(POLICY_REQUIRED_COLUMNS) - set(frame.columns))
    if missing_columns:
        report.add(
            "error",
            "missing_columns",
            f"missing required policy columns: {missing_columns}",
        )
        return report
    for column in POLICY_REQUIRED_COLUMNS:
        blank_rows = _blank_rows(frame, column)
        if blank_rows:
            report.add(
                "error",
                f"blank_{column}",
                f"required policy column {column!r} contains blank values",
                blank_rows,
            )
    _validate_utc_column(frame, "effective_from_utc", report)
    if "effective_to_utc" in frame.columns:
        _validate_utc_column(
            frame,
            "effective_to_utc",
            report,
            allow_blank=True,
        )
    invalid_hash = (
        frame.index[~frame["content_sha256"].astype(str).str.fullmatch(SHA256_PATTERN)]
        .astype(int)
        .tolist()
    )
    if invalid_hash:
        report.add(
            "error",
            "invalid_content_sha256",
            "content_sha256 must be a lowercase SHA-256 digest",
            invalid_hash,
        )
    invalid_actions = []
    for index, value in frame["allowed_actions_json"].items():
        try:
            actions = json.loads(str(value))
        except json.JSONDecodeError:
            invalid_actions.append(int(index))
            continue
        if (
            not isinstance(actions, list)
            or not actions
            or any(
                not isinstance(action, str) or not action.strip() for action in actions
            )
            or len(actions) != len(set(actions))
        ):
            invalid_actions.append(int(index))
    if invalid_actions:
        report.add(
            "error",
            "invalid_allowed_actions",
            "allowed_actions_json must be a non-empty JSON array of unique strings",
            invalid_actions,
        )
    return report
