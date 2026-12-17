"""Review times and workload for the dashboard. Standard library only, so the site starts without NumPy."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime
from statistics import median
from typing import Any, Literal


def _percentile(values: Sequence[float], share: float) -> float:
    """Linear interpolation between the two nearest values, the same result as ``numpy.percentile``."""
    ordered = sorted(values)
    place = (len(ordered) - 1) * share
    below = int(place)
    low, high = ordered[below], ordered[min(below + 1, len(ordered) - 1)]
    part = place - below
    return float(high - (high - low) * (1 - part) if part >= 0.5 else low + (high - low) * part)


def false_reviews_per_station_day(
    station_ids: Sequence[str],
    observed_at_utc: Sequence[str],
    review_ids: Sequence[str | None],
    reference_requires_review: Sequence[bool],
    eligible_station_ids: Sequence[str],
    eligible_dates_utc: Sequence[str],
) -> dict[str, Any]:
    """Measure unique unnecessary reviews per pre-registered eligible station-day.

    Repeated frames bearing the same review ID count once, so camera frame rate
    cannot inflate operator burden. A review is false when it was routed to an
    operator but the adjudicated reference says review was not required. The
    denominator is supplied independently from observations so missing rows do
    not silently remove a station-day from the metric.
    """
    lengths = {
        len(station_ids),
        len(observed_at_utc),
        len(review_ids),
        len(reference_requires_review),
    }
    if len(lengths) != 1:
        raise ValueError("station, time, review, and reference inputs must align")
    if len(eligible_station_ids) != len(eligible_dates_utc):
        raise ValueError("eligible station and date inputs must align")

    station_days: set[tuple[str, str]] = set()
    for station, day_text in zip(
        eligible_station_ids, eligible_dates_utc, strict=True
    ):
        normalized_station = str(station).strip()
        if not normalized_station:
            raise ValueError("eligible station IDs must be non-empty")
        try:
            day = datetime.strptime(str(day_text), "%Y-%m-%d").date().isoformat()
        except ValueError as exc:
            raise ValueError(
                f"eligible station-day date must be YYYY-MM-DD: {day_text!r}"
            ) from exc
        key = (normalized_station, day)
        if key in station_days:
            raise ValueError(f"duplicate eligible station-day: {key}")
        station_days.add(key)

    unique_reviews: dict[str, bool] = {}
    for station, timestamp, review_id, required in zip(
        station_ids,
        observed_at_utc,
        review_ids,
        reference_requires_review,
        strict=True,
    ):
        normalized_station = str(station).strip()
        if not normalized_station:
            raise ValueError("station IDs must be non-empty")
        try:
            parsed = datetime.fromisoformat(str(timestamp))
        except ValueError as exc:
            raise ValueError(f"invalid observation timestamp: {timestamp!r}") from exc
        if parsed.tzinfo is None:
            raise ValueError("observation timestamps must include a timezone")
        utc_day = parsed.astimezone(UTC).date().isoformat()
        if review_id is None or not str(review_id).strip():
            continue
        if (normalized_station, utc_day) not in station_days:
            raise ValueError(
                "review observation falls outside the pre-registered eligible "
                f"station-days: {(normalized_station, utc_day)}"
            )
        normalized_review = str(review_id).strip()
        previously_required = unique_reviews.get(normalized_review)
        if previously_required is not None and previously_required != bool(required):
            raise ValueError(
                f"review {normalized_review!r} has conflicting adjudications"
            )
        unique_reviews[normalized_review] = bool(required)

    false_count = sum(not required for required in unique_reviews.values())
    denominator = len(station_days)
    return {
        "false_review_count": false_count,
        "total_review_count": len(unique_reviews),
        "station_days": denominator,
        "false_reviews_per_station_day": (
            false_count / denominator if denominator else None
        ),
        "reviews_per_station_day": (
            len(unique_reviews) / denominator if denominator else None
        ),
        "evaluated_observations": len(station_ids),
    }


PilotAcknowledgementStatus = Literal["ON_TIME", "LATE", "UNACKNOWLEDGED", "PENDING"]


def classify_pilot_acknowledgement(
    onset: datetime,
    acknowledged: datetime | None,
    *,
    acknowledgement_window_minutes: int | None,
    observation_end_utc: datetime | None,
) -> tuple[PilotAcknowledgementStatus, float | None]:
    """Classify one case using the same clocks as the aggregate metrics."""
    onset = onset.astimezone(UTC)
    acknowledged = acknowledged.astimezone(UTC) if acknowledged is not None else None
    delay = (
        (acknowledged - onset).total_seconds() / 60.0
        if acknowledged is not None
        else None
    )
    if delay is not None and delay < 0:
        raise ValueError("acknowledgement cannot precede anomaly onset")
    if observation_end_utc is not None:
        assert acknowledgement_window_minutes is not None
        if onset > observation_end_utc or (
            acknowledged is not None and acknowledged > observation_end_utc
        ):
            raise ValueError("case timestamps cannot follow the observation end")
        followup_minutes = (observation_end_utc - onset).total_seconds() / 60.0
        if followup_minutes < acknowledgement_window_minutes:
            return "PENDING", delay
        if delay is not None and delay > acknowledgement_window_minutes:
            return "LATE", delay
    return ("UNACKNOWLEDGED", None) if delay is None else ("ON_TIME", delay)


def acknowledgement_time_summary(
    case_ids: Sequence[str],
    station_ids: Sequence[str],
    anomaly_onset_utc: Sequence[str],
    acknowledged_at_utc: Sequence[str | None],
    *,
    acknowledgement_window_minutes: int | None = None,
    observation_end_utc: datetime | None = None,
) -> dict[str, Any]:
    """Summarize delays, optionally at a fixed follow-up horizon for each case."""
    if (acknowledgement_window_minutes is None) != (observation_end_utc is None):
        raise ValueError("the acknowledgement window and observation end are required together")
    if acknowledgement_window_minutes is not None and (
        type(acknowledgement_window_minutes) is not int
        or acknowledgement_window_minutes <= 0
    ):
        raise ValueError("the acknowledgement window must be a positive integer")
    if observation_end_utc is not None:
        if observation_end_utc.utcoffset() is None:
            raise ValueError("observation end must include a timezone")
        observation_end_utc = observation_end_utc.astimezone(UTC)
    lengths = {
        len(case_ids),
        len(station_ids),
        len(anomaly_onset_utc),
        len(acknowledged_at_utc),
    }
    if len(lengths) != 1:
        raise ValueError("case, station, onset, and acknowledgement inputs must align")
    if len(set(case_ids)) != len(case_ids):
        raise ValueError("case IDs must be unique")

    delays: list[float] = []
    no_acknowledgement = late = pending = 0
    for case_id, station_id, onset_text, acknowledgement_text in zip(
        case_ids,
        station_ids,
        anomaly_onset_utc,
        acknowledged_at_utc,
        strict=True,
    ):
        if not str(case_id).strip() or not str(station_id).strip():
            raise ValueError("case and station IDs must be non-empty")
        try:
            onset = datetime.fromisoformat(str(onset_text))
        except ValueError as exc:
            raise ValueError(f"invalid anomaly onset: {onset_text!r}") from exc
        if onset.tzinfo is None:
            raise ValueError("anomaly onset timestamps must include a timezone")
        acknowledged = None
        if acknowledgement_text is not None and str(acknowledgement_text).strip():
            try:
                acknowledged = datetime.fromisoformat(str(acknowledgement_text))
            except ValueError as exc:
                raise ValueError(
                    f"invalid acknowledgement timestamp: {acknowledgement_text!r}"
                ) from exc
            if acknowledged.tzinfo is None:
                raise ValueError("acknowledgement timestamps must include a timezone")
        status, delay = classify_pilot_acknowledgement(
            onset,
            acknowledged,
            acknowledgement_window_minutes=acknowledgement_window_minutes,
            observation_end_utc=observation_end_utc,
        )
        if status == "PENDING":
            pending += 1
        elif status == "LATE":
            late += 1
        elif status == "UNACKNOWLEDGED":
            no_acknowledgement += 1
        else:
            assert delay is not None
            delays.append(delay)

    total = len(case_ids)
    acknowledged_count = len(delays)
    mature = total - pending
    summary = {
        "median_acknowledgement_minutes": (
            float(median(delays)) if delays else None
        ),
        "p90_acknowledgement_minutes": (
            _percentile(delays, 0.9) if delays else None
        ),
        "acknowledged_cases": acknowledged_count,
        "unacknowledged_cases": no_acknowledgement + late,
        "total_cases": total,
        "acknowledgement_coverage": (
            acknowledged_count / mature if mature else None
        ),
    }
    if acknowledgement_window_minutes is not None:
        summary.update(
            acknowledgement_window_minutes=acknowledgement_window_minutes,
            mature_cases=mature,
            pending_followup_cases=pending,
            late_acknowledgement_cases=late,
            no_acknowledgement_record_cases=no_acknowledgement,
            slowest_acknowledgement_minutes=sorted(delays, reverse=True)[:3],
        )
    return summary
