"""Controlled second-reading replays and hash-linked synthetic operator traces."""

from datetime import datetime
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict

from hydroshield.evaluation.pilot_cohort import Digest
from hydroshield.research_runs import receipt_digest

from .app.schemas import PilotMetricsRequest
from .pilot_review_gate import (
    GateReading,
    ReviewGateFixture,
    apply_review_gate,
    utc_timestamp,
)


class SecondReadingBranch(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    second_reading: GateReading
    rule_evaluated_at_utc: AwareDatetime
    operator_decided_at_utc: AwareDatetime
    operator_id: Literal["demo-duty-operator"]
    operator_decision: Literal[
        "REQUEST_MANUAL_VERIFICATION", "ACKNOWLEDGE_SUSTAINED_REVIEW"
    ]


class SecondReadingFixture(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    schema_version: Literal[1]
    review_id: Literal["FRESH-distinct-2"]
    matched_cohort_sha256: Digest
    source_evidence_sha256: Digest
    below: SecondReadingBranch
    above: SecondReadingBranch


def operator_trace(
    fixture: SecondReadingFixture,
    branch: SecondReadingBranch,
    gate_evidence_sha256: str,
    disposition: str,
    sensor_id: str,
    valid_breaches: int,
) -> dict:
    events = []
    previous = fixture.source_evidence_sha256
    for name, occurred, actor, details in (
        (
            "SECOND_READING_OBSERVED",
            branch.second_reading.observed_at_utc,
            sensor_id,
            branch.second_reading.model_dump(mode="json"),
        ),
        (
            "RULE_EVALUATED",
            branch.rule_evaluated_at_utc,
            "review-gate",
            {
                "disposition": disposition,
                "valid_breaches": valid_breaches,
                "evidence_sha256": gate_evidence_sha256,
            },
        ),
        (
            "OPERATOR_DISPOSITION",
            branch.operator_decided_at_utc,
            branch.operator_id,
            {"decision": branch.operator_decision, "role": "Duty operator"},
        ),
    ):
        event = {
            "event_type": name,
            "occurred_at_utc": utc_timestamp(occurred),
            "actor_id": actor,
            "review_id": fixture.review_id,
            "matched_cohort_sha256": fixture.matched_cohort_sha256,
            "previous_sha256": previous,
            "details": details,
        }
        previous = receipt_digest(event)
        events.append({**event, "event_sha256": previous})
    return {
        "review_id": fixture.review_id,
        "decision": branch.operator_decision,
        "basis": "SYNTHETIC_REPLAY",
        "anchor_sha256": fixture.source_evidence_sha256,
        "head_sha256": previous,
        "events": events,
    }


def replay_second_readings(
    request: PilotMetricsRequest,
    gate: ReviewGateFixture,
    previous_audit: dict,
    fixture: SecondReadingFixture,
) -> dict[str, tuple[PilotMetricsRequest, dict, dict]]:
    if (fixture.matched_cohort_sha256, fixture.source_evidence_sha256) != (
        gate.matched_cohort_sha256,
        previous_audit["evidence_sha256"],
    ):
        raise ValueError("second-reading replay belongs to different matched evidence")
    original_trace = next(
        (
            row
            for row in previous_audit["trace"]
            if row["review_id"] == fixture.review_id
        ),
        None,
    )
    original_window = next(
        (window for window in gate.windows if window.review_id == fixture.review_id),
        None,
    )
    cutoff = request.observation_end_utc
    if original_trace is None or original_window is None or cutoff is None:
        raise ValueError(
            "second-reading replay needs the source review window and cutoff"
        )
    earlier, scheduled = map(datetime.fromisoformat, original_trace["expected_utc"])
    threshold = previous_audit["threshold_ntu"]
    if (
        original_trace["disposition"] != "KEEP_INCOMPLETE_WINDOW"
        or len(original_window.readings) != 1
        or original_window.readings[0].observed_at_utc != earlier
        or original_window.readings[0].quality_status != "valid"
        or original_window.readings[0].value_ntu <= threshold
    ):
        raise ValueError(
            "second-reading replay requires one elevated first reading and a missing second slot"
        )
    if (
        not fixture.below.second_reading.value_ntu
        < threshold
        < fixture.above.second_reading.value_ntu
    ):
        raise ValueError("second-reading variants must bracket the fixture threshold")

    results = {}
    for key, branch, expected_gate, expected_decision in (
        (
            "fresh_second_below",
            fixture.below,
            "KEEP_ISOLATED_BREACH",
            "REQUEST_MANUAL_VERIFICATION",
        ),
        (
            "fresh_second_above",
            fixture.above,
            "KEEP_SUSTAINED_BREACH",
            "ACKNOWLEDGE_SUSTAINED_REVIEW",
        ),
    ):
        reading = branch.second_reading
        if reading.observed_at_utc != scheduled or reading.quality_status != "valid":
            raise ValueError(
                "second-reading replay needs a valid sample in the scheduled slot"
            )
        if (
            not scheduled
            <= branch.rule_evaluated_at_utc
            < branch.operator_decided_at_utc
            <= cutoff
        ):
            raise ValueError(
                "second-reading replay events must follow the sample and precede cutoff"
            )
        updated = original_window.model_copy(
            update={"readings": [*original_window.readings, reading]}
        )
        replay_gate = gate.model_copy(
            update={
                "windows": [
                    updated if window.review_id == fixture.review_id else window
                    for window in gate.windows
                ],
            }
        )
        screened, audit = apply_review_gate(
            request, replay_gate, fixture.matched_cohort_sha256
        )
        outcome = next(
            row for row in audit["trace"] if row["review_id"] == fixture.review_id
        )
        if (outcome["disposition"], branch.operator_decision) != (
            expected_gate,
            expected_decision,
        ):
            raise ValueError(
                "simulated operator decision does not match the evidence gate disposition"
            )
        results[key] = (
            screened,
            audit,
            operator_trace(
                fixture,
                branch,
                audit["evidence_sha256"],
                outcome["disposition"],
                gate.sensor_id,
                outcome["valid_breaches"],
            ),
        )
    return results
