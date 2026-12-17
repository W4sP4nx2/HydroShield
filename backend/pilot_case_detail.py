"""Typed synthetic case evidence from timing records and a separate adjudication."""

from __future__ import annotations

from datetime import UTC, timedelta
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict

from hydroshield.evaluation.pilot_times import (
    PilotAcknowledgementStatus,
    classify_pilot_acknowledgement,
)
from hydroshield.evaluation.pilot_cohort import Digest, Identifier
from hydroshield.evaluation.pilot_comparison import (
    FixedHorizonReport,
    NonnegativeMinutes,
)
from hydroshield.research_runs import receipt_digest

from .app.schemas import PilotMetricsRequest


class PilotCaseAdjudication(BaseModel):
    """Explicit study-fixture labels for the two matched arms."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    schema_version: Literal[1]
    matched_cohort_sha256: Digest
    adjudication_revision: Identifier
    baseline_missed_case_ids: list[str]
    pilot_missed_case_ids: list[str]


class AcknowledgementTrace(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    status: PilotAcknowledgementStatus
    acknowledged_at_utc: AwareDatetime | None
    delay_minutes: NonnegativeMinutes | None
    independently_missed: bool | None


class PilotCaseTrace(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    matched_cohort_sha256: Digest
    adjudication_revision: Identifier
    case_id: str
    station_id: str
    onset_at_utc: AwareDatetime
    deadline_at_utc: AwareDatetime
    baseline: AcknowledgementTrace
    pilot: AcknowledgementTrace


def arm_traces(
    request: PilotMetricsRequest, report: FixedHorizonReport, missed_case_ids: list[str]
) -> dict[str, AcknowledgementTrace]:
    misses = set(missed_case_ids)
    if len(misses) != len(missed_case_ids):
        raise ValueError("adjudicated case IDs must be unique")
    if len(misses) != report.missed_event_count:
        raise ValueError(
            "adjudicated case IDs must reconcile to the missed-event count"
        )

    outcomes = {}
    for case in request.cases:
        status, delay = classify_pilot_acknowledgement(
            case.anomaly_onset_utc,
            case.acknowledged_at_utc,
            acknowledgement_window_minutes=report.acknowledgement.acknowledgement_window_minutes,
            observation_end_utc=report.cohort_binding.observation_end_utc,
        )
        outcomes[case.case_id] = AcknowledgementTrace(
            status=status,
            acknowledged_at_utc=case.acknowledged_at_utc.astimezone(UTC)
            if case.acknowledged_at_utc is not None
            else None,
            delay_minutes=delay,
            independently_missed=None
            if status == "PENDING"
            else case.case_id in misses,
        )
    mature_case_ids = {
        key for key, record in outcomes.items() if record.status != "PENDING"
    }
    if not misses.issubset(mature_case_ids):
        raise ValueError("adjudicated missed cases must be in the mature cohort")
    return outcomes


def build_case_details(
    *,
    matched_cohort_sha256: str,
    adjudication: PilotCaseAdjudication,
    baseline_request: PilotMetricsRequest,
    baseline_report: FixedHorizonReport,
    pilot_request: PilotMetricsRequest,
    pilot_report: FixedHorizonReport,
) -> dict:
    if matched_cohort_sha256 != adjudication.matched_cohort_sha256:
        raise ValueError("case adjudication belongs to a different pilot cohort")

    baseline = arm_traces(
        baseline_request, baseline_report, adjudication.baseline_missed_case_ids
    )
    pilot = arm_traces(pilot_request, pilot_report, adjudication.pilot_missed_case_ids)
    horizon = timedelta(
        minutes=pilot_report.acknowledgement.acknowledgement_window_minutes
    )
    cases = []
    for case in pilot_request.cases:
        onset = case.anomaly_onset_utc.astimezone(UTC)
        evidence = PilotCaseTrace(
            matched_cohort_sha256=matched_cohort_sha256,
            adjudication_revision=adjudication.adjudication_revision,
            case_id=case.case_id,
            station_id=case.station_id,
            onset_at_utc=onset,
            deadline_at_utc=onset + horizon,
            baseline=baseline[case.case_id],
            pilot=pilot[case.case_id],
        ).model_dump(mode="json")
        cases.append({**evidence, "case_evidence_sha256": receipt_digest(evidence)})
    return {
        "adjudication_revision": adjudication.adjudication_revision,
        "observation_end_utc": pilot_report.cohort_binding.model_dump(mode="json")[
            "observation_end_utc"
        ],
        "cases": cases,
    }
