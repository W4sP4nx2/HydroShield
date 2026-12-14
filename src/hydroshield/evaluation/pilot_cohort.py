"""Canonical identity of an independently registered pilot cohort."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import UTC, date, datetime
from typing import Annotated

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
)

from hydroshield.research_runs import receipt_digest


Identifier = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=256)
]
Digest = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]


class PilotCohortScope(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    site_id: Identifier
    rule_revision: Identifier


class PilotCohortBinding(PilotCohortScope):
    case_roster_sha256: Digest
    station_day_calendar_sha256: Digest
    observation_end_utc: AwareDatetime

    @field_validator("observation_end_utc")
    @classmethod
    def normalize_cutoff(cls, value: datetime) -> datetime:
        return value.astimezone(UTC)


def bind_pilot_cohort(
    scope: PilotCohortScope,
    *,
    cases: Iterable[tuple[str, str, datetime]],
    station_days: Iterable[tuple[str, date]],
    observation_end_utc: datetime,
) -> PilotCohortBinding:
    """Hash roster and calendar from validated records, excluding arm outcomes."""
    roster = sorted(
        (case_id, station_id, onset.astimezone(UTC).isoformat())
        for case_id, station_id, onset in cases
    )
    calendar = sorted((station_id, day.isoformat()) for station_id, day in station_days)
    return PilotCohortBinding(
        **scope.model_dump(),
        case_roster_sha256=receipt_digest({"cases": roster}),
        station_day_calendar_sha256=receipt_digest({"eligible_station_days": calendar}),
        observation_end_utc=observation_end_utc,
    )
