"""Independently registered synthetic cohort for a workload-policy check."""

from collections import Counter
from datetime import UTC, date, timedelta
from statistics import mean
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from hydroshield.evaluation.pilot_cohort import Identifier

from .app.schemas import (
    EligibleStationDay,
    PilotCaseOutcome,
    PilotMetricsRequest,
    PilotReviewOutcome,
)
from .pilot_workload import ReviewPacket


class FreshCase(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    case_id: Identifier
    qualified_at_utc: AwareDatetime
    baseline_minutes: int = Field(ge=0)
    pilot_minutes: int = Field(ge=0)


class FreshWorkloadFixture(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    schema_version: Literal[1]
    cohort_id: Identifier
    site_id: Identifier
    station_id: Identifier
    rule_revision: Identifier
    workload_policy_revision: Identifier
    acknowledgement_window_minutes: int = Field(gt=0)
    observation_end_utc: AwareDatetime
    eligible_dates_utc: list[date] = Field(min_length=2)
    cases: list[FreshCase] = Field(min_length=1)
    baseline_extra_reviews: list[PilotReviewOutcome]
    pilot_extra_reviews: list[PilotReviewOutcome]
    review_packets: list[ReviewPacket]
    similar_warranted_pairs: list[tuple[Identifier, Identifier]] = Field(min_length=1)

    def arm(self, *, pilot: bool) -> PilotMetricsRequest:
        extras = self.pilot_extra_reviews if pilot else self.baseline_extra_reviews
        cases = []
        reviews = list(extras)
        for case in self.cases:
            minutes = case.pilot_minutes if pilot else case.baseline_minutes
            cases.append(
                PilotCaseOutcome(
                    case_id=case.case_id,
                    station_id=self.station_id,
                    anomaly_onset_utc=case.qualified_at_utc,
                    acknowledged_at_utc=case.qualified_at_utc
                    + timedelta(minutes=minutes),
                )
            )
            reviews.append(
                PilotReviewOutcome(
                    review_id=f"{case.case_id}-review",
                    station_id=self.station_id,
                    observed_at_utc=case.qualified_at_utc,
                    reference_requires_review=True,
                )
            )
        return PilotMetricsRequest.model_validate(
            {
                "cases": cases,
                "reviews": reviews,
                "missed_event_count": 0,
                "acknowledgement_window_minutes": self.acknowledgement_window_minutes,
                "observation_end_utc": self.observation_end_utc,
                "cohort_scope": {
                    "site_id": self.site_id,
                    "rule_revision": self.rule_revision,
                },
                "eligible_station_days": [
                    EligibleStationDay(station_id=self.station_id, date_utc=day)
                    for day in self.eligible_dates_utc
                ],
            }
        )

    def confirmed_near_matches(self, kept: list[str]) -> list[dict]:
        packets = {packet.review_id: packet for packet in self.review_packets}
        warranted = set(kept)
        result = []
        for earlier_id, later_id in self.similar_warranted_pairs:
            if not {earlier_id, later_id} <= packets.keys() & warranted:
                raise ValueError(
                    "similar alert examples require two retained warranted packets"
                )
            earlier, later = packets[earlier_id], packets[later_id]
            same_id = earlier.packet_id == later.packet_id
            same_payload = earlier.payload_sha256 == later.payload_sha256
            if same_id == same_payload:
                raise ValueError(
                    "similar alert examples must match just one packet field"
                )
            result.append(
                {
                    "earlier_review_id": earlier_id,
                    "later_review_id": later_id,
                    "different_field": "Payload digest" if same_id else "Packet ID",
                }
            )
        return result


def workload_line(request: PilotMetricsRequest) -> dict:
    """Fit retained daily review counts. The fit is outside the pilot guardrails."""
    if len({item.station_id for item in request.eligible_station_days}) != 1:
        raise ValueError("the daily workload fit needs one station")
    calendar = sorted(item.date_utc for item in request.eligible_station_days)
    first_day = calendar[0]
    counts = Counter(
        review.observed_at_utc.astimezone(UTC).date() for review in request.reviews
    )
    days = [(day - first_day).days + 1 for day in calendar]
    reviews = [counts[day] for day in calendar]
    mean_day, mean_reviews = mean(days), mean(reviews)
    variance = sum((day - mean_day) ** 2 for day in days)
    if len(set(calendar)) != len(calendar) or variance == 0:
        raise ValueError("the daily workload fit needs distinct dates")
    slope = (
        sum(
            (day - mean_day) * (count - mean_reviews)
            for day, count in zip(days, reviews, strict=True)
        )
        / variance
    )
    intercept = mean_reviews - slope * mean_day
    return {
        "points": [
            {"day": day, "date_utc": date_utc.isoformat(), "reviews": count}
            for day, date_utc, count in zip(days, calendar, reviews, strict=True)
        ],
        "mean_day": mean_day,
        "mean_reviews": mean_reviews,
        "best_slope": slope,
        "best_intercept": intercept,
        "flat_mse": mean((count - mean_reviews) ** 2 for count in reviews),
        "best_mse": mean(
            (count - (slope * day + intercept)) ** 2
            for day, count in zip(days, reviews, strict=True)
        ),
    }
