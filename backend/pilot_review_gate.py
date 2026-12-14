"""Conservative synthetic queue gate based on two scheduled sensor readings."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, FiniteFloat

from hydroshield.evaluation.pilot_cohort import Digest, Identifier
from hydroshield.research_runs import receipt_digest
from hydroshield.telemetry import RobustRule, evaluate_rules

from .app.schemas import PilotMetricsRequest, PilotReviewOutcome
from .intake_rehearsal import RULE


class GateReading(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    observed_at_utc: AwareDatetime
    value_ntu: FiniteFloat = Field(ge=0)
    quality_status: Literal["valid", "suspect"]


class ReviewWindow(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    review_id: Identifier
    readings: list[GateReading]


class ReviewGateFixture(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    schema_version: Literal[1]
    policy_revision: Identifier
    matched_cohort_sha256: Digest
    source_request_sha256: Digest
    station_id: Identifier
    sensor_id: Literal["fixture-north-turbidity"]
    source_revision: Literal["north-intake-telemetry-fixture-v1"]
    calibration_revision: Literal["north-turbidity-cal-v1"]
    windows: list[ReviewWindow]


def utc_timestamp(stamp: datetime) -> str:
    return stamp.astimezone(UTC).isoformat().replace("+00:00", "Z")


def trace_window(
    rule: RobustRule, review: PilotReviewOutcome, window: ReviewWindow
) -> dict:
    end = review.observed_at_utc.astimezone(UTC)
    expected = (end - timedelta(minutes=5), end)
    observed = sorted(window.readings, key=lambda reading: reading.observed_at_utc)
    usable = [
        reading
        for reading in observed
        if reading.quality_status == "valid" and reading.observed_at_utc in expected
    ]
    (findings,) = evaluate_rules(
        (
            {
                "record_id": reading.observed_at_utc.isoformat(),
                "source_kind": rule.source_kind,
                "jurisdiction": rule.jurisdiction,
                "basin_id": rule.basin_id,
                "station_id": review.station_id,
                "measurement_name": rule.measurement,
                "quality_status": reading.quality_status,
                "value": reading.value_ntu,
                "unit": rule.unit,
            }
            for reading in usable
        ),
        (rule,),
    )

    complete = tuple(reading.observed_at_utc for reading in usable) == expected and len(
        observed
    ) == len(expected)
    if not complete:
        disposition = "KEEP_INCOMPLETE_WINDOW"
    elif findings.triggered:
        disposition = "KEEP_SUSTAINED_BREACH"
    elif findings.breaches:
        disposition = "KEEP_ISOLATED_BREACH"
    else:
        disposition = "CLOSE_NO_BREACH"

    return {
        "review_id": review.review_id,
        "station_id": review.station_id,
        "expected_utc": [utc_timestamp(stamp) for stamp in expected],
        "readings": [
            {
                **reading.model_dump(mode="json"),
                "observed_at_utc": utc_timestamp(reading.observed_at_utc),
            }
            for reading in observed
        ],
        "valid_breaches": findings.breaches,
        "disposition": disposition,
    }


def apply_review_gate(
    request: PilotMetricsRequest, fixture: ReviewGateFixture, matched_cohort_sha256: str
) -> tuple[PilotMetricsRequest, dict]:
    request_sha256 = receipt_digest(request.model_dump(mode="json"))
    if (fixture.matched_cohort_sha256, fixture.source_request_sha256) != (
        matched_cohort_sha256,
        request_sha256,
    ):
        raise ValueError(
            "review gate fixture belongs to different matched source records"
        )
    if request.cohort_scope is None or {
        review.station_id for review in request.reviews
    } != {fixture.station_id}:
        raise ValueError(
            "review gate fixture is outside the approved synthetic station scope"
        )
    windows = {window.review_id: window for window in fixture.windows}
    if len(windows) != len(fixture.windows) or windows.keys() != {
        review.review_id for review in request.reviews
    }:
        raise ValueError(
            "review gate requires one evidence window per candidate review"
        )

    rule = replace(
        RULE, station_id=fixture.station_id, rule_id=request.cohort_scope.rule_revision
    )
    trace = [
        trace_window(rule, review, windows[review.review_id])
        for review in request.reviews
    ]
    closed = {
        row["review_id"] for row in trace if row["disposition"] == "CLOSE_NO_BREACH"
    }
    # The reference labels score the policy only after its decisions are made.
    warranted = {
        review.review_id
        for review in request.reviews
        if review.reference_requires_review
    }
    if warranted & closed:
        raise ValueError("the evidence gate would close a warranted review")
    kept = [review for review in request.reviews if review.review_id not in closed]
    result = PilotMetricsRequest.model_validate(
        {**request.model_dump(), "reviews": kept}
    )
    return result, {
        "policy_revision": fixture.policy_revision,
        "evidence_sha256": receipt_digest(fixture.model_dump(mode="json")),
        "source_revision": fixture.source_revision,
        "sensor_id": fixture.sensor_id,
        "calibration_revision": fixture.calibration_revision,
        "threshold_ntu": rule.upper_limit,
        "trace": trace,
        "warranted_review_ids": sorted(warranted),
    }
