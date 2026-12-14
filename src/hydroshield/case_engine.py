from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any, Iterable, Mapping

from hydroshield.telemetry import RobustRule, evaluate_rules


PRIMARY_SOURCES = frozenset({"iot", "scada", "laboratory"})
ALL_SOURCES = ("camera", "iot", "scada", "climate", "laboratory")
CLAIM_CEILING = "RISK_SIGNAL_ONLY_HUMAN_AND_LAB_CONFIRMATION_REQUIRED"


def evaluate_case(
    *,
    case_id: str,
    case_kind: str,
    basin_id: str,
    jurisdiction: str,
    station_id: str,
    case_time_utc: str,
    records: Iterable[Mapping[str, Any]],
    rules: Iterable[RobustRule],
    policies: Iterable[Mapping[str, Any]],
    window_minutes: int = 30,
) -> dict[str, Any]:
    """Assemble a reference-only case from records available at the case time."""
    if case_kind not in {"WATER_QUALITY_INCIDENT", "FLOOD_CONTEXT"}:
        raise ValueError("unsupported case kind")
    if window_minutes <= 0:
        raise ValueError("window_minutes must be positive")
    if not all(value.strip() for value in (case_id, basin_id, jurisdiction, station_id)):
        raise ValueError("case and scope identifiers must be non-empty")
    case_time = _utc(case_time_utc)
    window = timedelta(minutes=window_minutes)

    grouped: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    validation_errors: list[dict[str, str]] = []
    camera_scope_errors: list[dict[str, str]] = []
    seen_record_ids: set[str] = set()
    for record in records:
        source = str(record.get("source_kind", ""))
        record_id = str(record.get("record_id", ""))
        if source not in ALL_SOURCES:
            validation_errors.append(
                {"record_id": record_id, "code": "UNKNOWN_SOURCE_KIND"}
            )
            continue
        if any(
            str(record.get(key, "")) != expected
            for key, expected in (
                ("basin_id", basin_id),
                ("jurisdiction", jurisdiction),
                ("station_id", station_id),
            )
        ):
            errors = (
                camera_scope_errors
                if source == "camera" and case_kind == "WATER_QUALITY_INCIDENT"
                else validation_errors
            )
            errors.append({"record_id": record_id, "code": "EVIDENCE_SCOPE_MISMATCH"})
            continue
        if record_id in seen_record_ids:
            validation_errors.append(
                {"record_id": record_id, "code": "DUPLICATE_RECORD_ID"}
            )
            continue
        seen_record_ids.add(record_id)
        observed = _utc(str(record["observed_at_utc"]))
        if not case_time - window <= observed <= case_time:
            continue
        if source == "laboratory":
            reported_at = record.get("reported_at_utc")
            if not reported_at or _utc(str(reported_at)) > case_time:
                continue
        grouped[source].append(record)

    # Reject the mixed-scope camera stream without suppressing the independent
    # water-quality decision. A flood case still requires trustworthy context.
    if camera_scope_errors:
        grouped.pop("camera", None)

    findings = evaluate_rules(
        [*grouped.get("iot", []), *grouped.get("scada", [])], rules
    )
    detector_trigger_ids = {
        record_id
        for finding in findings
        if finding.triggered
        for record_id in finding.trigger_record_ids
    }
    valid_laboratory_ids = {
        str(record["record_id"])
        for record in grouped.get("laboratory", [])
        if record.get("quality_status") == "valid"
    }
    laboratory_trigger_ids = {
        str(record["record_id"])
        for record in grouped.get("laboratory", [])
        if record.get("quality_status") == "valid"
        and record.get("interpretation") == "ABNORMAL"
        and str(record.get("decision_basis", "")).strip()
    }
    accepted_camera_ids = {
        str(record["record_id"])
        for record in grouped.get("camera", [])
        if record.get("quality_status") == "valid"
        and record.get("decision_status") == "ACCEPTED"
    }
    climate_ids = {
        str(record["record_id"])
        for record in grouped.get("climate", [])
        if record.get("quality_status") == "valid"
        and record.get("event_status") == "TRIGGERED"
        and str(record.get("decision_basis", "")).strip()
    }

    if case_kind == "WATER_QUALITY_INCIDENT":
        trigger_ids = detector_trigger_ids | laboratory_trigger_ids
    else:
        trigger_ids = accepted_camera_ids | climate_ids

    trigger_sources = sorted(
        {
            source
            for source, source_records in grouped.items()
            if any(str(record["record_id"]) in trigger_ids for record in source_records)
        }
    )
    incident_status = (
        "INVALID"
        if validation_errors
        else "PASS"
        if trigger_ids
        else "INSUFFICIENT_EVIDENCE"
    )
    vision_status = (
        "INVALID" if camera_scope_errors else _vision_status(grouped.get("camera", []))
    )
    policy_ids = active_policy_ids(
        policies, case_time=case_time, basin_id=basin_id, jurisdiction=jurisdiction
    )
    rag_eligible = incident_status == "PASS" and bool(policy_ids)
    evidence_ids = {
        source: [str(record["record_id"]) for record in source_records]
        for source, source_records in grouped.items()
    }
    status = "EVIDENCE_ACCEPTED" if incident_status == "PASS" else "NEEDS_HUMAN_REVIEW"
    return {
        "status": status,
        "case_id": case_id,
        "case_kind": case_kind,
        "basin_id": basin_id,
        "jurisdiction": jurisdiction,
        "station_id": station_id,
        "case_time_utc": case_time.isoformat().replace("+00:00", "Z"),
        "vision_context_status": vision_status,
        "incident_evidence_status": incident_status,
        "trigger_source_kinds": trigger_sources,
        "trigger_record_ids": sorted(trigger_ids),
        "rag_eligible": rag_eligible,
        "review_required": not rag_eligible,
        "claim_ceiling": CLAIM_CEILING,
        "lab_evidence_present": bool(valid_laboratory_ids),
        "evidence_record_ids": evidence_ids,
        "applicable_policy_ids": policy_ids,
        "missing_streams": [source for source in ALL_SOURCES if source not in grouped],
        "validation_errors": validation_errors + camera_scope_errors,
        "detector_findings": [finding.to_dict() for finding in findings],
    }


def scope_is_approved(
    approved_scopes: Iterable[Mapping[str, Any]],
    *,
    jurisdiction: str,
    basin_id: str,
    station_id: str,
) -> bool:
    for scope in approved_scopes:
        if (
            scope.get("jurisdiction") == jurisdiction
            and scope.get("basin_id") == basin_id
            and station_id in scope.get("station_ids", [])
        ):
            return True
    return False


def _vision_status(records: Iterable[Mapping[str, Any]]) -> str:
    decisions = {
        str(record.get("decision_status"))
        for record in records
        if record.get("quality_status") == "valid"
    }
    if not decisions:
        return "INSUFFICIENT_EVIDENCE"
    if "SENSOR_DEGRADED" in decisions:
        return "SENSOR_DEGRADED"
    if "NEEDS_HUMAN_REVIEW" in decisions:
        return "NEEDS_HUMAN_REVIEW"
    return "PASS" if "ACCEPTED" in decisions else "INVALID"


def active_policy_ids(
    policies: Iterable[Mapping[str, Any]],
    *,
    case_time: datetime,
    basin_id: str,
    jurisdiction: str,
) -> list[str]:
    """Return exact-scope policy IDs effective at the supplied UTC instant."""
    selected = []
    for policy in policies:
        if policy.get("basin_id") != basin_id or policy.get("jurisdiction") != jurisdiction:
            continue
        start = _utc(str(policy["effective_from_utc"]))
        end_text = str(policy.get("effective_to_utc", "")).strip()
        end = _utc(end_text) if end_text else None
        if start <= case_time and (end is None or case_time <= end):
            selected.append(str(policy["policy_id"]))
    return sorted(selected)


def _utc(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("timestamps must include an explicit timezone")
    return parsed.astimezone(timezone.utc)
