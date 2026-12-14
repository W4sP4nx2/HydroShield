"""Describe when the readings supporting a source-time qualification were available."""

from bisect import bisect_left
from datetime import datetime

from .intake_replay_inputs import IntakeReplayInput
from .turbidity_replay import SensorReplay


def report_intake_arrival(
    study: IntakeReplayInput, sensor: SensorReplay, cases: list[dict],
) -> dict:
    """Keep workflow-feed arrival evidence distinct from the source-time KPI."""
    first_recorded_arrival: dict[datetime, datetime] = {}
    timestamped_rows = late_rows = 0
    for row in study.readings:
        arrival = row.ingested_at
        if arrival is None:
            continue
        timestamped_rows += 1
        late_rows += arrival > study.observation_end
        if row.quality == "usable" and row.value is not None:
            first_recorded_arrival[row.observed_at] = min(
                first_recorded_arrival.get(row.observed_at, arrival), arrival,
            )

    case_arrivals = []
    unknown_cases = late_cases = 0
    for case in cases:
        qualified = case["qualified_at_utc"]
        if qualified is None:
            continue
        index = bisect_left(sensor.stamps, qualified)
        support = sensor.stamps[index + 1 - sensor.required_readings : index + 1]
        arrivals = [first_recorded_arrival[stamp] for stamp in support if stamp in first_recorded_arrival]
        available_at = max(arrivals) if len(arrivals) == len(support) else None
        if available_at is None:
            status = "UNVERIFIED"
            unknown_cases += 1
        elif available_at > study.observation_end:
            status = "AFTER_OBSERVATION_CUTOFF"
            late_cases += 1
        else:
            status = "VERIFIED_BY_OBSERVATION_CUTOFF"

        case_arrivals.append({
            "case_id": case["case_id"],
            "status": status,
            "qualifying_values_proven_available_at_utc": available_at,
            "seconds_after_source_qualification": (
                (available_at - qualified).total_seconds() if available_at is not None else None
            ),
        })

    return {
        "reading_rows_with_arrival": timestamped_rows,
        "reading_rows_without_arrival": len(study.readings) - timestamped_rows,
        "reading_rows_known_arriving_after_cutoff": late_rows,
        "qualified_cases_unverified": unknown_cases,
        "qualified_cases_arriving_after_cutoff": late_cases,
        "qualified_cases_available_by_cutoff": len(case_arrivals) - unknown_cases - late_cases,
        "qualified_case_arrivals": case_arrivals,
    }
