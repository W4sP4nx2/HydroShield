from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any, Mapping


class ReadinessStage(StrEnum):
    DATA = "data"
    MODEL = "model"
    SERVICE = "service"


@dataclass(frozen=True)
class ReadinessReport:
    stage: ReadinessStage
    ready: bool
    blockers: tuple[str, ...] = ()
    evidence: Mapping[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


DATA_REQUIRED_KEYS = frozenset(
    {
        "authorization_id",
        "authorized_scope",
        "source_contract_version",
        "source_reports",
        "split_strategy",
        "outcome_definitions",
        "blocking_gaps",
    }
)
PRIMARY_SOURCE_KINDS = frozenset({"iot", "scada", "laboratory"})
OUTCOME_DEFINITIONS = frozenset(
    {
        "anomaly_onset",
        "operator_acknowledgement",
        "review_episode",
        "station_day",
    }
)


def assess_data_readiness(payload: Mapping[str, Any]) -> ReadinessReport:
    """Validate the evidence receipt that permits model development.

    This gate deliberately uses required facts instead of an averaged score. A
    single missing authorization, scope, source report, split, or outcome
    definition keeps the data blocked.
    """
    blockers: list[str] = []
    missing_keys = sorted(DATA_REQUIRED_KEYS - set(payload))
    if missing_keys:
        blockers.append("DATA_RECEIPT_MISSING_FIELDS")

    if not str(payload.get("authorization_id", "")).strip():
        blockers.append("DATA_AUTHORIZATION_MISSING")

    scope = payload.get("authorized_scope")
    if not isinstance(scope, Mapping) or not all(
        str(scope.get(key, "")).strip() for key in ("jurisdiction", "basin_id")
    ):
        blockers.append("DATA_SCOPE_MISSING")
    elif not isinstance(scope.get("station_ids"), list) or not scope["station_ids"]:
        blockers.append("DATA_STATIONS_MISSING")

    if not isinstance(payload.get("source_contract_version"), int):
        blockers.append("DATA_CONTRACT_VERSION_INVALID")

    reports = payload.get("source_reports")
    if not isinstance(reports, Mapping) or not reports:
        blockers.append("SOURCE_REPORTS_MISSING")
    else:
        available_primary = PRIMARY_SOURCE_KINDS.intersection(reports)
        if not available_primary:
            blockers.append("PRIMARY_SOURCE_MISSING")
        for source, report in reports.items():
            if not isinstance(report, Mapping) or report.get("status") != "ready":
                blockers.append(f"SOURCE_NOT_READY:{source}")
                continue
            if not isinstance(report.get("records_checked"), int) or report[
                "records_checked"
            ] < 1:
                blockers.append(f"SOURCE_ROW_COUNT_INVALID:{source}")
            if report.get("contract_errors") != 0:
                blockers.append(f"SOURCE_CONTRACT_ERRORS:{source}")
            if not _sha256_text(report.get("source_sha256")):
                blockers.append(f"SOURCE_HASH_INVALID:{source}")
            if not isinstance(report.get("group_count"), int) or report[
                "group_count"
            ] < 1:
                blockers.append(f"SOURCE_GROUPS_MISSING:{source}")
            for coverage in ("timezone_coverage", "unit_coverage"):
                if report.get(coverage) != 1.0:
                    blockers.append(f"SOURCE_{coverage.upper()}_INCOMPLETE:{source}")
            if source == "laboratory" and report.get("method_coverage") != 1.0:
                blockers.append("SOURCE_METHOD_COVERAGE_INCOMPLETE:laboratory")
            if not all(
                _valid_utc(report.get(key))
                for key in ("time_start_utc", "time_end_utc")
            ):
                blockers.append(f"SOURCE_TIME_RANGE_INVALID:{source}")

    if payload.get("split_strategy") != "facility_then_time_block":
        blockers.append("GROUPED_TIME_SPLIT_MISSING")

    outcomes = payload.get("outcome_definitions")
    if not isinstance(outcomes, Mapping):
        blockers.append("OUTCOME_DEFINITIONS_MISSING")
    else:
        missing_outcomes = OUTCOME_DEFINITIONS - set(outcomes)
        if missing_outcomes:
            blockers.append("OUTCOME_DEFINITIONS_INCOMPLETE")
        elif any(not str(value).strip() for value in outcomes.values()):
            blockers.append("OUTCOME_DEFINITIONS_INCOMPLETE")

    declared_gaps = payload.get("blocking_gaps")
    if not isinstance(declared_gaps, list):
        blockers.append("BLOCKING_GAPS_INVALID")
    elif declared_gaps:
        blockers.append("DECLARED_DATA_GAPS_REMAIN")

    unique_blockers = tuple(dict.fromkeys(blockers))
    return ReadinessReport(
        stage=ReadinessStage.DATA,
        ready=not unique_blockers,
        blockers=unique_blockers,
        evidence={
            "authorization_id": payload.get("authorization_id"),
            "source_kinds": sorted(reports) if isinstance(reports, Mapping) else [],
            "split_strategy": payload.get("split_strategy"),
        },
    )


def _sha256_text(value: Any) -> bool:
    text = str(value or "")
    return len(text) == 64 and all(character in "0123456789abcdef" for character in text)


def _valid_utc(value: Any) -> bool:
    text = str(value or "")
    if not text.endswith(("Z", "+00:00")):
        return False
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).tzinfo is not None
    except ValueError:
        return False


def combine_readiness(
    stage: ReadinessStage,
    *reports: ReadinessReport,
    evidence: Mapping[str, Any] | None = None,
) -> ReadinessReport:
    blockers = tuple(
        dict.fromkeys(
            blocker for report in reports for blocker in report.blockers
        )
    )
    return ReadinessReport(
        stage=stage,
        ready=all(report.ready for report in reports) and not blockers,
        blockers=blockers,
        evidence=evidence or {},
    )
