"""Compare matched fixed-horizon metrics. Output is evidence for human review."""

from __future__ import annotations

import math
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, model_validator

from hydroshield.evaluation.pilot_cohort import PilotCohortBinding
from hydroshield.research_runs import receipt_digest


NonnegativeMinutes = Annotated[FiniteFloat, Field(ge=0)]
Count = Annotated[int, Field(ge=0)]
Fraction = Annotated[FiniteFloat, Field(ge=0, le=1)]


class FixedHorizonAcknowledgement(BaseModel):
    model_config = ConfigDict(strict=True, extra="ignore")

    acknowledgement_window_minutes: int = Field(gt=0)
    total_cases: Count
    mature_cases: Count
    pending_followup_cases: Count
    acknowledged_cases: Count
    unacknowledged_cases: Count
    late_acknowledgement_cases: Count
    no_acknowledgement_record_cases: Count
    median_acknowledgement_minutes: NonnegativeMinutes | None
    p90_acknowledgement_minutes: NonnegativeMinutes | None
    slowest_acknowledgement_minutes: list[NonnegativeMinutes] = Field(max_length=3)
    acknowledgement_coverage: Fraction | None

    @model_validator(mode="after")
    def verify_cohort(self) -> FixedHorizonAcknowledgement:
        if (
            self.total_cases != self.mature_cases + self.pending_followup_cases
            or self.mature_cases != self.acknowledged_cases + self.unacknowledged_cases
            or self.unacknowledged_cases
            != self.late_acknowledgement_cases + self.no_acknowledgement_record_cases
        ):
            raise ValueError("fixed-horizon case counts do not reconcile")
        coverage = self.acknowledgement_coverage
        if self.mature_cases:
            if coverage is None or not math.isclose(
                coverage, self.acknowledged_cases / self.mature_cases
            ):
                raise ValueError(
                    "acknowledgement coverage does not match mature case counts"
                )
        elif coverage is not None:
            raise ValueError(
                "acknowledgement coverage is undefined without mature cases"
            )
        slowest = self.slowest_acknowledgement_minutes
        median, p90 = (
            self.median_acknowledgement_minutes,
            self.p90_acknowledgement_minutes,
        )
        if not self.acknowledged_cases:
            if median is not None or p90 is not None or slowest:
                raise ValueError(
                    "latency is undefined without an in-window acknowledgement"
                )
        elif (
            median is None
            or p90 is None
            or not slowest
            or not median <= p90 <= slowest[0] <= self.acknowledgement_window_minutes
            or len(slowest) != min(3, self.acknowledged_cases)
            or slowest != sorted(slowest, reverse=True)
        ):
            raise ValueError("within-horizon latency statistics are inconsistent")
        return self


class ReviewBurden(BaseModel):
    model_config = ConfigDict(strict=True, extra="ignore")

    station_days: int = Field(gt=0)
    false_review_count: Count
    total_review_count: Count

    @model_validator(mode="after")
    def verify_counts(self) -> ReviewBurden:
        if self.false_review_count > self.total_review_count:
            raise ValueError("false reviews cannot exceed total reviews")
        return self


class FixedHorizonReport(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    metric_contract_version: Literal["1.2"]
    cohort_binding: PilotCohortBinding
    acknowledgement: FixedHorizonAcknowledgement
    review_burden: ReviewBurden
    missed_event_count: Count

    @model_validator(mode="after")
    def verify_missed_event_count(self) -> FixedHorizonReport:
        if self.missed_event_count > self.acknowledgement.mature_cases:
            raise ValueError("missed_event_count cannot exceed the mature case cohort")
        return self


class PilotCohortMismatch(ValueError):
    def __init__(self, fields: tuple[str, ...], message: str):
        super().__init__(message)
        self.fields = fields


def compare_pilot_reports(
    baseline: FixedHorizonReport,
    pilot: FixedHorizonReport,
) -> dict:
    """Check speed and guardrails without inferring source authority or pilot readiness."""
    before, after = baseline.acknowledgement, pilot.acknowledgement
    first_cohort = baseline.cohort_binding.model_dump(mode="json")
    second_cohort = pilot.cohort_binding.model_dump(mode="json")
    mismatches = [
        field for field, value in first_cohort.items() if value != second_cohort[field]
    ]
    if before.acknowledgement_window_minutes != after.acknowledgement_window_minutes:
        mismatches.append("acknowledgement_window_minutes")
    if (
        before.total_cases != after.total_cases
        or before.mature_cases != after.mature_cases
        or baseline.review_burden.station_days != pilot.review_burden.station_days
    ):
        mismatches.append("denominator_counts")
    if mismatches:
        fields = tuple(mismatches)
        messages = {
            ("acknowledgement_window_minutes",): "both reports must use the same follow-up horizon",
            ("denominator_counts",): "matched pilot cohort reports must agree on denominator counts",
        }
        raise PilotCohortMismatch(
            fields, messages.get(fields, f"pilot cohort mismatch: {', '.join(fields)}")
        )

    unknown: list[str] = []
    holds: list[str] = []

    def compare_guardrail(name: str, left: float | None, right: float | None) -> None:
        if left is None or right is None:
            unknown.append(name)
        elif right > left:
            holds.append(name)

    before_coverage, after_coverage = (
        before.acknowledgement_coverage,
        after.acknowledgement_coverage,
    )
    # Coverage is the only guardrail where a larger value is better.
    compare_guardrail("COVERAGE_FELL", after_coverage, before_coverage)
    compare_guardrail(
        "P90_INCREASED",
        before.p90_acknowledgement_minutes,
        after.p90_acknowledgement_minutes,
    )
    old_burden, new_burden = baseline.review_burden, pilot.review_burden
    compare_guardrail(
        "FALSE_REVIEWS_PER_STATION_DAY_INCREASED",
        old_burden.false_review_count / old_burden.station_days,
        new_burden.false_review_count / new_burden.station_days,
    )
    compare_guardrail(
        "TOTAL_REVIEWS_PER_STATION_DAY_INCREASED",
        old_burden.total_review_count / old_burden.station_days,
        new_burden.total_review_count / new_burden.station_days,
    )
    compare_guardrail(
        "MISSED_EVENTS_INCREASED", baseline.missed_event_count, pilot.missed_event_count
    )

    old_median, new_median = (
        before.median_acknowledgement_minutes,
        after.median_acknowledgement_minutes,
    )
    saved = (
        old_median - new_median
        if old_median is not None and new_median is not None
        else None
    )
    fraction = (
        saved / old_median
        if saved is not None and old_median is not None and old_median > 0
        else None
    )
    relative_met = fraction >= 0.25 if fraction is not None else None
    if relative_met is None:
        unknown.append("RELATIVE_REDUCTION_UNDEFINED")

    if holds:
        decision = "HOLD"
    elif unknown:
        decision = "INSUFFICIENT_EVIDENCE"
    elif not relative_met:
        decision = "TARGET_NOT_MET"
    else:
        decision = "READY_FOR_HUMAN_REVIEW"

    return {
        "matched_cohort_sha256": receipt_digest(
            {
                **first_cohort,
                "acknowledgement_window_minutes": before.acknowledgement_window_minutes,
            }
        ),
        "decision": decision,
        "guardrail_failures": holds,
        "unevaluated": unknown,
        "median_minutes_saved": saved,
        "relative_reduction_percent": fraction * 100 if fraction is not None else None,
        "meets_25_percent_hypothesis": relative_met,
        "baseline": baseline.model_dump(mode="json"),
        "pilot": pilot.model_dump(mode="json"),
    }
