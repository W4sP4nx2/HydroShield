"""Build metrics reports from validated pilot inputs."""

from hydroshield.evaluation.pilot_times import (
    acknowledgement_time_summary,
    false_reviews_per_station_day,
)

from .schemas import (
    BoundPilotMetricsResponse,
    PilotMetricsRequest,
    PilotMetricsResponse,
)


def build_pilot_metrics(
    request: PilotMetricsRequest,
) -> PilotMetricsResponse | BoundPilotMetricsResponse:
    acknowledgement = acknowledgement_time_summary(
        case_ids=[item.case_id for item in request.cases],
        station_ids=[item.station_id for item in request.cases],
        anomaly_onset_utc=[
            item.anomaly_onset_utc.isoformat() for item in request.cases
        ],
        acknowledged_at_utc=[
            item.acknowledged_at_utc.isoformat()
            if item.acknowledged_at_utc is not None
            else None
            for item in request.cases
        ],
        acknowledgement_window_minutes=request.acknowledgement_window_minutes,
        observation_end_utc=request.observation_end_utc,
    )
    if (
        request.acknowledgement_window_minutes is not None
        and request.missed_event_count > acknowledgement["mature_cases"]
    ):
        raise ValueError("missed_event_count cannot exceed the mature case cohort")
    review_burden = false_reviews_per_station_day(
        station_ids=[item.station_id for item in request.reviews],
        observed_at_utc=[item.observed_at_utc.isoformat() for item in request.reviews],
        review_ids=[item.review_id for item in request.reviews],
        reference_requires_review=[
            item.reference_requires_review for item in request.reviews
        ],
        eligible_station_ids=[
            item.station_id for item in request.eligible_station_days
        ],
        eligible_dates_utc=[
            item.date_utc.isoformat() for item in request.eligible_station_days
        ],
    )
    metrics = dict(
        acknowledgement=acknowledgement,
        review_burden=review_burden,
        missed_event_count=request.missed_event_count,
    )
    binding = request.cohort_binding()
    if binding is not None:
        return BoundPilotMetricsResponse(**metrics, cohort_binding=binding)
    return PilotMetricsResponse(
        **metrics,
        metric_contract_version=(
            "1.1" if request.acknowledgement_window_minutes is not None else "1.0"
        ),
    )
