"""A frozen, synthetic intake workflow backed by the production evidence kernel."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from backend.app.schemas import (
    IoTSourceRecord,
    LaboratorySourceRecord,
    ScadaSourceRecord,
)
from hydroshield.case_engine import evaluate_case
from hydroshield.evaluation.pilot_times import acknowledgement_time_summary
from hydroshield.research_runs import receipt_digest
from hydroshield.telemetry import RobustRule

STATION = "SYN-INTAKE"
BASIN = "SYN-BASIN"
JURISDICTION = "SYNTHETIC"
CUTOFF = "2026-12-05T12:00:00Z"
HORIZON_MINUTES = 60
SIMULATED_ACK_MINUTES = 12
MAX_SENSOR_AGE_MINUTES = 2
INTAKE_LIMIT = 30.0  # NTU. Fictional.
RULE = RobustRule(
    rule_id="synthetic-intake-turbidity-v1",
    source_kind="iot",
    jurisdiction=JURISDICTION,
    basin_id=BASIN,
    station_id=STATION,
    measurement="turbidity",
    unit="NTU",
    baseline_median=10.0,
    baseline_mad=0.0,
    robust_z_threshold=3.0,
    upper_limit=INTAKE_LIMIT,
    required_observations=2,
    minimum_breaches=2,
)

DemoRole = Literal["Duty operator", "Duty supervisor", "OT lead"]
DEMO_ACTORS: dict[str, DemoRole] = {
    "demo-duty-operator": "Duty operator",
    "demo-duty-supervisor": "Duty supervisor",
    "demo-ot-lead": "OT lead",
}


@dataclass(frozen=True)
class HandoffPlan:
    action: str
    recipient_role: str
    requires_acknowledgement: bool
    approver_role: DemoRole = "Duty supervisor"


WATER_HANDOFF = HandoffPlan("water_quality_review", "Water-quality analyst", True)
STALE_HANDOFF = HandoffPlan("check_sensor_feed", "OT lead", False)


@dataclass(frozen=True)
class ReferenceEvent:
    case_id: str
    expected_times: tuple[str, str]
    reference_qualified_at: str


# Independent, frozen labels for the exercise. No detector output or review data
# contributes to this cohort or its observation cutoff.
REFERENCE_EVENTS = (
    ReferenceEvent(
        "INTAKE-01",
        ("2026-12-05T09:00:00Z", "2026-12-05T09:05:00Z"),
        "2026-12-05T09:05:00Z",
    ),
    ReferenceEvent(
        "INTAKE-02",
        ("2026-12-05T10:00:00Z", "2026-12-05T10:05:00Z"),
        "2026-12-05T10:05:00Z",
    ),
)


def reading(record_id: str, observed_at: str, value: float) -> IoTSourceRecord:
    return IoTSourceRecord(
        record_id=record_id,
        source_kind="iot",
        basin_id=BASIN,
        jurisdiction=JURISDICTION,
        station_id=STATION,
        observed_at_utc=observed_at,
        source_revision="synthetic-feed-v1",
        quality_status="valid",
        sensor_id="SYN-TURBIDITY-01",
        measurement_name="turbidity",
        value=value,
        unit="NTU",
        calibration_revision="synthetic-calibration-v1",
    )


def observed_readings() -> dict[str, tuple[IoTSourceRecord, ...]]:
    return {
        "INTAKE-01": (
            reading("READ-0900", "2026-12-05T09:00:00Z", 34),
            reading("READ-0905", "2026-12-05T09:05:00Z", 38),
        ),
        "INTAKE-02": (reading("READ-1000", "2026-12-05T10:00:00Z", 36),),
    }


def supporting_records(
    event: ReferenceEvent,
) -> tuple[ScadaSourceRecord, ScadaSourceRecord, LaboratorySourceRecord]:
    fresh = event.case_id == "INTAKE-01"
    scope = {
        "basin_id": BASIN,
        "jurisdiction": JURISDICTION,
        "station_id": STATION,
        "quality_status": "valid",
    }
    historian = {
        "source_kind": "scada",
        "source_revision": "synthetic-scada-v1",
        "asset_id": "SYN-INTAKE-PLC",
        "value_type": "string",
        "unit": "state",
        "historian_revision": "synthetic-historian-v1",
        "observed_at_utc": event.expected_times[-1],
    }
    pump = ScadaSourceRecord(
        **scope,
        **historian,
        record_id=f"{event.case_id}-PUMP",
        tag_name="intake_pump_status",
        value="RUNNING",
    )
    feed = ScadaSourceRecord(
        **scope,
        **historian,
        record_id=f"{event.case_id}-FEED",
        tag_name="turbidity_feed_status",
        value="CURRENT" if fresh else "LAST_VALUE_HELD",
    )
    return (
        pump,
        feed,
        LaboratorySourceRecord(
            **scope,
            record_id=f"{event.case_id}-LAB",
            source_kind="laboratory",
            source_revision="synthetic-lab-v1",
            observed_at_utc=event.expected_times[-1],
            collected_at_utc=event.expected_times[0],
            reported_at_utc=event.expected_times[-1],
            sample_id=f"{event.case_id}-SAMPLE",
            laboratory_id="SYN-LAB",
            analyte="Raw-water bench turbidity",
            result_value=35 if fresh else 18,
            result_unit="NTU",
            method_id="SYN-BENCH-TURBIDITY",
            detection_limit=0.1,
            qualifier="reported",
            interpretation="ABNORMAL" if fresh else "NORMAL",
            decision_basis="Compared with the fictional 30 NTU raw-water review threshold.",
        ),
    )


def sensor_health(case_time: str, usable: dict[str, dict]) -> dict:
    latest = max(usable, default=None)
    age = (
        (
            datetime.fromisoformat(case_time) - datetime.fromisoformat(latest)
        ).total_seconds()
        / 60
        if latest
        else None
    )
    return {
        "state": "MISSING"
        if age is None
        else "STALE"
        if age > MAX_SENSOR_AGE_MINUTES
        else "CURRENT",
        "last_observed_at_utc": latest,
        "age_minutes": age,
        "max_age_minutes": MAX_SENSOR_AGE_MINUTES,
    }


def evaluate_event(
    event: ReferenceEvent, readings: tuple[IoTSourceRecord, ...]
) -> dict:
    records = [item.model_dump(mode="json") for item in readings]
    usable = {
        record["observed_at_utc"]: record
        for record in records
        if record["quality_status"] == "valid"
        and record["observed_at_utc"] in event.expected_times
        and (record["station_id"], record["basin_id"], record["jurisdiction"])
        == (STATION, BASIN, JURISDICTION)
        and (
            record["sensor_id"],
            record["calibration_revision"],
            record["measurement_name"],
            record["unit"],
        )
        == ("SYN-TURBIDITY-01", "synthetic-calibration-v1", "turbidity", "NTU")
    }
    missing = sorted(set(event.expected_times) - usable.keys())
    health = sensor_health(event.expected_times[-1], usable)
    pump, feed, lab = supporting_records(event)
    context_records = [item.model_dump(mode="json") for item in (pump, feed, lab)]
    result = evaluate_case(
        case_id=event.case_id,
        case_kind="WATER_QUALITY_INCIDENT",
        basin_id=BASIN,
        jurisdiction=JURISDICTION,
        station_id=STATION,
        case_time_utc=event.expected_times[-1],
        records=[*records, *context_records],
        rules=(RULE,),
        policies=(),
        window_minutes=5,
    )
    # The library can qualify an incident from an abnormal lab result. The
    # registered intake pilot specifically measures the scheduled IoT rule.
    qualified = (
        not missing
        and len(records) == len(event.expected_times)
        and health["state"] == "CURRENT"
        and result["incident_evidence_status"] == "PASS"
        and {record["record_id"] for record in usable.values()}.issubset(
            result["trigger_record_ids"]
        )
    )
    plan = (
        WATER_HANDOFF
        if qualified
        else (
            STALE_HANDOFF
            if health["state"] == "STALE" and not result["validation_errors"]
            else None
        )
    )
    evidence = {
        "case_id": event.case_id,
        "station_id": STATION,
        "rule": asdict(RULE),
        "expected_times": event.expected_times,
        "missing_times": missing,
        "records": records,
        "scada_records": context_records[:2],
        "laboratory_result": context_records[2],
        "sensor_health": health,
        "trigger_record_ids": sorted(record["record_id"] for record in usable.values())
        if qualified
        else [],
        "state": "QUALIFIED" if qualified else "HELD",
        "qualified_at_utc": event.expected_times[-1] if qualified else None,
        "claim_ceiling": result["claim_ceiling"],
        "handoff": asdict(plan) if plan else None,
    }
    return {
        **evidence,
        "evidence_sha256": receipt_digest(evidence),
        "usable_reading_ids_by_time": {
            at: record["record_id"] for at, record in usable.items()
        },
    }


def evaluated_cases() -> dict[str, dict]:
    readings = observed_readings()
    return {
        event.case_id: evaluate_event(event, readings[event.case_id])
        for event in REFERENCE_EVENTS
    }


class IntakeRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    case_id: Literal["INTAKE-01", "INTAKE-02"]
    evidence_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    recorded_at_utc: str


class Acknowledgement(IntakeRecord):
    reviewer: str = Field(min_length=1, max_length=70)
    simulated_acknowledged_at_utc: str


class HandoffApproval(IntakeRecord):
    action: Literal["water_quality_review", "check_sensor_feed"]
    recipient_role: Literal["Water-quality analyst", "OT lead"]
    approved_by: str
    approver_role: DemoRole
    acknowledgement_receipt_sha256: str | None = Field(pattern=r"^[0-9a-f]{64}$")
    execution_mode: Literal["LOCAL_SIMULATION"] = "LOCAL_SIMULATION"

    @model_validator(mode="after")
    def follows_plan(self):
        plan = next(item for item in (WATER_HANDOFF, STALE_HANDOFF) if item.action == self.action)
        if self.recipient_role != plan.recipient_role or self.approver_role != plan.approver_role:
            raise ValueError("The handoff must follow its plan.")
        return self


def approve_handoff(
    case: dict, actor_id: str, acknowledgement: Acknowledgement | None
) -> HandoffApproval:
    plan = case["handoff"]
    role = DEMO_ACTORS[actor_id]
    if plan is None:
        raise ValueError("This case has no eligible handoff.")
    if role != plan["approver_role"]:
        raise PermissionError(
            f"Only the {plan['approver_role']} can approve this handoff."
        )
    if plan["requires_acknowledgement"] and (
        acknowledgement is None
        or acknowledgement.case_id != case["case_id"]
        or acknowledgement.evidence_sha256 != case["evidence_sha256"]
    ):
        raise ValueError("A duty operator must acknowledge this evidence first.")
    return HandoffApproval(
        case_id=case["case_id"],
        action=plan["action"],
        recipient_role=plan["recipient_role"],
        approved_by=actor_id,
        approver_role=role,
        evidence_sha256=case["evidence_sha256"],
        acknowledgement_receipt_sha256=receipt_digest(acknowledgement.model_dump())
        if acknowledgement
        else None,
        recorded_at_utc=datetime.now(timezone.utc).isoformat(),
    )


def acknowledgement_for(case: dict, reviewer: str) -> Acknowledgement:
    qualified_at = datetime.fromisoformat(case["qualified_at_utc"])
    simulated = qualified_at + timedelta(minutes=SIMULATED_ACK_MINUTES)
    return Acknowledgement(
        case_id=case["case_id"],
        reviewer=reviewer,
        evidence_sha256=case["evidence_sha256"],
        simulated_acknowledged_at_utc=simulated.isoformat(),
        recorded_at_utc=datetime.now(timezone.utc).isoformat(),
    )


def pilot_receipt(
    cases: dict[str, dict], acknowledgements: dict[str, Acknowledgement]
) -> dict:
    outcomes = acknowledgement_time_summary(
        case_ids=[event.case_id for event in REFERENCE_EVENTS],
        station_ids=[STATION] * len(REFERENCE_EVENTS),
        anomaly_onset_utc=[event.reference_qualified_at for event in REFERENCE_EVENTS],
        acknowledged_at_utc=[
            acknowledgements[event.case_id].simulated_acknowledged_at_utc
            if event.case_id in acknowledgements
            else None
            for event in REFERENCE_EVENTS
        ],
        acknowledgement_window_minutes=HORIZON_MINUTES,
        observation_end_utc=datetime.fromisoformat(CUTOFF),
    )
    missed = [
        event.case_id
        for event in REFERENCE_EVENTS
        if cases[event.case_id]["state"] != "QUALIFIED"
    ]
    return {
        **outcomes,
        "decision": "HOLD"
        if missed or outcomes["unacknowledged_cases"]
        else "READY_FOR_HUMAN_REVIEW",
        "missed_event_ids": missed,
        "cohort_sha256": receipt_digest(
            {"events": [asdict(event) for event in REFERENCE_EVENTS], "cutoff": CUTOFF}
        ),
        "observation_end_utc": CUTOFF,
    }
