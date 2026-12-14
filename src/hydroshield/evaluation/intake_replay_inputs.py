"""Normalized single-point records for an authorized historical intake replay."""

from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    FiniteFloat,
    field_validator,
    model_validator,
)

from .pilot_cohort import Identifier

NonnegativeValue = Annotated[FiniteFloat, Field(ge=0)]
PositiveInteger = Annotated[int, Field(gt=0, strict=True)]


def parse_timestamp(value: str | datetime) -> datetime:
    if isinstance(value, str):
        return datetime.fromisoformat(value)
    if not isinstance(value, datetime):
        raise ValueError("use an ISO 8601 timestamp with an explicit offset")
    return value


Timestamp = Annotated[
    AwareDatetime,
    BeforeValidator(parse_timestamp),
    AfterValidator(lambda value: value.astimezone(UTC)),
]


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)


class Schedule(Record):
    start: Timestamp
    end: Timestamp
    interval_seconds: PositiveInteger

    @property
    def step(self) -> timedelta:
        return timedelta(seconds=self.interval_seconds)

    @model_validator(mode="after")
    def validate_grid(self):
        if self.end <= self.start or (self.end - self.start) % self.step:
            raise ValueError("schedule must span a positive whole number of intervals")
        return self


class TurbidityRule(Record):
    revision: Identifier
    effective_from: Timestamp
    effective_until: Timestamp | None = None
    unit: Identifier
    threshold: NonnegativeValue
    comparison: Literal[">", ">="]
    consecutive_readings: PositiveInteger
    minimum_duration_seconds: int = Field(ge=0, strict=True)

    def required_readings(self, interval_seconds: int) -> int:
        return max(
            self.consecutive_readings,
            (self.minimum_duration_seconds + interval_seconds - 1) // interval_seconds + 1,
        )


class Reading(Record):
    point_id: Identifier
    observed_at: Timestamp
    unit: Identifier
    value: NonnegativeValue | None
    quality: Literal["usable", "suspect", "unknown"]
    ingested_at: Timestamp | None = None

    @model_validator(mode="after")
    def check_arrival_clock(self):
        if self.ingested_at is not None and self.ingested_at < self.observed_at:
            raise ValueError("ingested_at cannot precede the observation")
        return self


class VerifiedEvent(Record):
    case_id: Identifier
    point_id: Identifier
    search_start: Timestamp
    search_end: Timestamp
    acknowledgement_log: Literal["complete", "unavailable"]


class AcknowledgementLogEntry(Record):
    case_id: Identifier
    occurred_at: Timestamp
    action: Literal[
        "human_acknowledgement", "notification", "referral", "closed", "other"
    ]
    role: Literal["duty_operator", "water_quality_analyst", "other"]
    authenticated: bool = Field(strict=True)


class AdjudicatedReview(Record):
    review_id: Identifier
    point_id: Identifier
    surfaced_at: Timestamp
    requires_review: bool = Field(strict=True)
    case_id: Identifier | None


class IntakeReplayBase(Record):
    schema_version: Literal[1]
    data_class: Literal["utility_historical", "synthetic_fixture"]
    site_name: Identifier
    point_id: Identifier
    authorization_reference: Identifier
    source_revisions: dict[
        Literal[
            "readings", "rule", "events", "acknowledgements", "calendar", "reviews"
        ],
        Identifier,
    ]
    local_timezone: Identifier
    schedule: Schedule
    rule: TurbidityRule
    readings: list[Reading]
    verified_events: list[VerifiedEvent]
    acknowledgement_entries: list[AcknowledgementLogEntry]
    acknowledgement_window_minutes: PositiveInteger
    observation_end: Timestamp

    @field_validator("local_timezone")
    @classmethod
    def validate_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except ZoneInfoNotFoundError as exc:
            raise ValueError("local_timezone must name a valid IANA timezone") from exc
        return value

    @model_validator(mode="after")
    def validate_base_scope(self):
        schedule = self.schedule
        if self.rule.effective_from > schedule.start or (
            self.rule.effective_until is not None
            and self.rule.effective_until < schedule.end
        ):
            raise ValueError(
                "one documented rule revision must cover the whole replay schedule"
            )
        if self.observation_end < schedule.end - schedule.step:
            raise ValueError("observation cutoff must cover the replay schedule")
        revisions = {"readings", "rule", "events", "acknowledgements"}
        if not revisions <= self.source_revisions.keys():
            raise ValueError(
                "source revision references are required for all supplied extracts"
            )
        step = schedule.step
        for row in self.readings:
            if row.point_id != self.point_id or row.unit != self.rule.unit:
                raise ValueError(
                    "every sensor reading must match the registered point and native unit"
                )
            if (
                not schedule.start <= row.observed_at < schedule.end
                or (row.observed_at - schedule.start) % step
            ):
                raise ValueError(
                    "readings must fall on the registered grid within the replay schedule"
                )
        events = {event.case_id: event for event in self.verified_events}
        if len(events) != len(self.verified_events):
            raise ValueError("verified case IDs must be unique")
        previous_end = None
        for event in sorted(events.values(), key=lambda item: item.search_start):
            if (
                event.point_id != self.point_id
                or not schedule.start
                <= event.search_start
                <= event.search_end
                < schedule.end
                or (previous_end is not None and event.search_start <= previous_end)
            ):
                raise ValueError(
                    "verified event windows must match the point and schedule and be disjoint"
                )
            previous_end = event.search_end
        for entry in self.acknowledgement_entries:
            if entry.case_id not in events or entry.occurred_at > self.observation_end:
                raise ValueError(
                    "acknowledgement entries must link to a verified case within follow-up"
                )
        return self


class IntakeReplayInput(IntakeReplayBase):
    eligible_local_days: list[date] = Field(min_length=1)
    adjudicated_reviews: list[AdjudicatedReview] | None

    @model_validator(mode="after")
    def validate_study_calendar(self):
        zone = ZoneInfo(self.local_timezone)
        schedule = self.schedule
        revisions = {"calendar"}
        if self.adjudicated_reviews is not None:
            if self.observation_end < schedule.end:
                raise ValueError(
                    "observation cutoff must reach the schedule end for a complete adjudicated review log"
                )
            revisions.add("reviews")
        if not revisions <= self.source_revisions.keys():
            raise ValueError(
                "source revision references are required for all supplied extracts"
            )
        days = set(self.eligible_local_days)
        first_day = schedule.start.astimezone(zone).date()
        last_day = (schedule.end - schedule.step).astimezone(zone).date()
        if len(days) != len(self.eligible_local_days) or any(
            not first_day <= day <= last_day for day in days
        ):
            raise ValueError(
                "eligible local dates must be unique and within the replay schedule"
            )
        events = {event.case_id: event for event in self.verified_events}
        if any(
            event.search_start.astimezone(zone).date() not in days
            for event in events.values()
        ):
            raise ValueError(
                "verified event windows must start on an eligible local date"
            )
        for review in self.adjudicated_reviews or ():
            event = events.get(review.case_id)
            in_calendar = (
                schedule.start <= review.surfaced_at < schedule.end
                and review.surfaced_at.astimezone(zone).date() in days
            )
            in_followup = (
                schedule.end <= review.surfaced_at <= self.observation_end
                and event is not None
            )
            if (
                review.point_id != self.point_id
                or not (in_calendar or in_followup)
                or review.surfaced_at > self.observation_end
                or (
                    review.case_id is not None
                    and (event is None or review.surfaced_at < event.search_start)
                )
                or (not review.requires_review and review.case_id is not None)
            ):
                raise ValueError(
                    "review episodes must have eligible dates and consistent adjudication links"
                )
        return self
