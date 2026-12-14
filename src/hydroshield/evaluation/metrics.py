from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any, Literal

import numpy as np


def _same_shape(left: np.ndarray, right: np.ndarray) -> None:
    if left.shape != right.shape:
        raise ValueError(f"array shapes differ: {left.shape} != {right.shape}")


def _safe_ratio(numerator: float, denominator: float) -> float | None:
    return float(numerator / denominator) if denominator else None


def confusion_counts(
    truth: np.ndarray,
    prediction: np.ndarray,
    *,
    ignore_value: int = 255,
) -> dict[str, int]:
    truth = np.asarray(truth)
    prediction = np.asarray(prediction)
    _same_shape(truth, prediction)
    valid = truth != ignore_value
    invalid_predictions = {int(value) for value in np.unique(prediction[valid])} - {
        0,
        1,
    }
    invalid_truth = {int(value) for value in np.unique(truth[valid])} - {0, 1}
    if invalid_truth:
        raise ValueError(f"truth contains non-binary values: {sorted(invalid_truth)}")
    if invalid_predictions:
        raise ValueError(
            f"prediction contains non-binary values: {sorted(invalid_predictions)}"
        )
    target = truth[valid].astype(bool)
    predicted = prediction[valid].astype(bool)
    return {
        "true_positive": int(np.count_nonzero(target & predicted)),
        "true_negative": int(np.count_nonzero(~target & ~predicted)),
        "false_positive": int(np.count_nonzero(~target & predicted)),
        "false_negative": int(np.count_nonzero(target & ~predicted)),
        "valid_pixels": int(np.count_nonzero(valid)),
    }


def metrics_from_counts(counts: dict[str, int]) -> dict[str, Any]:
    tp = counts["true_positive"]
    tn = counts["true_negative"]
    fp = counts["false_positive"]
    fn = counts["false_negative"]
    water_iou = _safe_ratio(tp, tp + fp + fn)
    background_iou = _safe_ratio(tn, tn + fp + fn)
    defined_ious = [value for value in (background_iou, water_iou) if value is not None]
    return {
        **counts,
        "water_iou": water_iou,
        "background_iou": background_iou,
        "mean_iou": float(np.mean(defined_ious)) if defined_ious else None,
        "water_dice": _safe_ratio(2 * tp, 2 * tp + fp + fn),
        "water_precision": _safe_ratio(tp, tp + fp),
        "water_recall": _safe_ratio(tp, tp + fn),
    }


def segmentation_metrics(
    truth: np.ndarray,
    prediction: np.ndarray,
    *,
    ignore_value: int = 255,
) -> dict[str, Any]:
    return metrics_from_counts(
        confusion_counts(truth, prediction, ignore_value=ignore_value)
    )


def _interface(mask: np.ndarray, valid: np.ndarray) -> np.ndarray:
    mask = mask.astype(bool)
    boundary = np.zeros(mask.shape, dtype=bool)
    vertical_valid = valid[1:, :] & valid[:-1, :]
    vertical_change = (mask[1:, :] != mask[:-1, :]) & vertical_valid
    boundary[1:, :] |= vertical_change
    boundary[:-1, :] |= vertical_change
    horizontal_valid = valid[:, 1:] & valid[:, :-1]
    horizontal_change = (mask[:, 1:] != mask[:, :-1]) & horizontal_valid
    boundary[:, 1:] |= horizontal_change
    boundary[:, :-1] |= horizontal_change
    boundary &= valid
    if boundary.shape[0] > 1:
        boundary[[0, -1], :] = False
    if boundary.shape[1] > 1:
        boundary[:, [0, -1]] = False
    return boundary


def _dilate(mask: np.ndarray, radius: int) -> np.ndarray:
    if radius < 0:
        raise ValueError("boundary tolerance must be non-negative")
    if radius == 0:
        return mask.copy()
    height, width = mask.shape
    padded = np.pad(mask, radius, mode="constant", constant_values=False)
    result = np.zeros_like(mask, dtype=bool)
    for row_offset in range(2 * radius + 1):
        for column_offset in range(2 * radius + 1):
            result |= padded[
                row_offset : row_offset + height,
                column_offset : column_offset + width,
            ]
    return result


def has_target_boundary(truth: np.ndarray, *, ignore_value: int = 255) -> bool:
    """Determine reference support without using a model prediction."""
    truth = np.asarray(truth)
    if truth.ndim != 2:
        raise ValueError("boundary metrics require two-dimensional masks")
    return bool(np.any(_interface(truth == 1, truth != ignore_value)))


def boundary_metrics(
    truth: np.ndarray,
    prediction: np.ndarray,
    *,
    tolerance: int = 3,
    ignore_value: int = 255,
) -> dict[str, Any]:
    truth = np.asarray(truth)
    prediction = np.asarray(prediction)
    _same_shape(truth, prediction)
    if truth.ndim != 2:
        raise ValueError("boundary metrics require two-dimensional masks")
    confusion_counts(truth, prediction, ignore_value=ignore_value)
    valid = truth != ignore_value
    target_boundary = _interface(truth == 1, valid)
    predicted_boundary = _interface(prediction == 1, valid)
    target_count = int(np.count_nonzero(target_boundary))
    predicted_count = int(np.count_nonzero(predicted_boundary))
    if target_count == 0 and predicted_count == 0:
        return {
            "boundary_precision": None,
            "boundary_recall": None,
            "boundary_f1": None,
            "target_boundary_pixels": 0,
            "predicted_boundary_pixels": 0,
            "tolerance_pixels": tolerance,
        }
    target_neighborhood = _dilate(target_boundary, tolerance)
    predicted_neighborhood = _dilate(predicted_boundary, tolerance)
    precision = _safe_ratio(
        np.count_nonzero(predicted_boundary & target_neighborhood), predicted_count
    )
    recall = _safe_ratio(
        np.count_nonzero(target_boundary & predicted_neighborhood), target_count
    )
    if precision is None or recall is None or precision + recall == 0:
        f1 = 0.0
    else:
        f1 = 2.0 * precision * recall / (precision + recall)
    return {
        "boundary_precision": precision,
        "boundary_recall": recall,
        "boundary_f1": f1,
        "target_boundary_pixels": target_count,
        "predicted_boundary_pixels": predicted_count,
        "tolerance_pixels": tolerance,
    }


def waterline_error(
    truth: np.ndarray,
    prediction: np.ndarray,
    *,
    ignore_value: int = 255,
) -> dict[str, Any]:
    truth = np.asarray(truth)
    prediction = np.asarray(prediction)
    _same_shape(truth, prediction)
    if truth.ndim != 2:
        raise ValueError("waterline error requires two-dimensional masks")
    confusion_counts(truth, prediction, ignore_value=ignore_value)
    errors: list[int] = []
    reference_columns = 0
    missed_columns = 0
    for column in range(truth.shape[1]):
        valid = truth[:, column] != ignore_value
        target_rows = np.flatnonzero((truth[:, column] == 1) & valid)
        if not target_rows.size:
            continue
        reference_columns += 1
        predicted_rows = np.flatnonzero((prediction[:, column] == 1) & valid)
        if not predicted_rows.size:
            missed_columns += 1
            continue
        errors.append(abs(int(predicted_rows[0]) - int(target_rows[0])))
    return {
        "mean_absolute_waterline_error_px": (
            float(np.mean(errors)) if errors else None
        ),
        "reference_columns": reference_columns,
        "compared_columns": len(errors),
        "missed_columns": missed_columns,
        "miss_rate": _safe_ratio(missed_columns, reference_columns),
    }


def calibration_error(
    truth: np.ndarray,
    water_probability: np.ndarray,
    *,
    bins: int = 10,
    ignore_value: int = 255,
) -> dict[str, Any]:
    truth = np.asarray(truth)
    probability = np.asarray(water_probability, dtype=np.float64)
    _same_shape(truth, probability)
    if bins < 1:
        raise ValueError("bins must be at least one")
    valid = truth != ignore_value
    labels = truth[valid].astype(np.int8)
    values = probability[valid]
    if values.size == 0:
        return {"expected_calibration_error": None, "brier_score": None, "bins": bins}
    if not np.isfinite(values).all() or np.any((values < 0) | (values > 1)):
        raise ValueError("water probabilities must be finite and between zero and one")
    invalid_labels = {int(value) for value in np.unique(labels)} - {0, 1}
    if invalid_labels:
        raise ValueError(f"truth contains non-binary values: {sorted(invalid_labels)}")
    predicted = values >= 0.5
    confidence = np.where(predicted, values, 1.0 - values)
    correct = predicted == labels.astype(bool)
    edges = np.linspace(0.0, 1.0, bins + 1)
    ece = 0.0
    for index in range(bins):
        upper_inclusive = index == bins - 1
        in_bin = (confidence >= edges[index]) & (
            confidence <= edges[index + 1]
            if upper_inclusive
            else confidence < edges[index + 1]
        )
        if not in_bin.any():
            continue
        ece += float(in_bin.mean()) * abs(
            float(correct[in_bin].mean()) - float(confidence[in_bin].mean())
        )
    return {
        "expected_calibration_error": ece,
        "brier_score": float(np.mean((values - labels) ** 2)),
        "bins": bins,
        "calibration_pixels": int(values.size),
    }


def conformal_metrics(
    true_labels: Sequence[str],
    prediction_sets: Sequence[Sequence[str]],
) -> dict[str, Any]:
    if len(true_labels) != len(prediction_sets):
        raise ValueError("true labels and prediction sets must have equal length")
    if not true_labels:
        return {
            "coverage": None,
            "singleton_rate": None,
            "rejection_rate": None,
            "accepted_error_rate": None,
            "samples": 0,
        }
    covered = []
    singleton = []
    accepted_correct = []
    for truth, values in zip(true_labels, prediction_sets):
        prediction_set = set(values)
        covered.append(truth in prediction_set)
        is_singleton = len(prediction_set) == 1
        singleton.append(is_singleton)
        if is_singleton:
            accepted_correct.append(truth in prediction_set)
    sample_count = len(true_labels)
    singleton_count = sum(singleton)
    return {
        "coverage": sum(covered) / sample_count,
        "singleton_rate": singleton_count / sample_count,
        "rejection_rate": (sample_count - singleton_count) / sample_count,
        "accepted_error_rate": (
            float(1.0 - np.mean(accepted_correct)) if accepted_correct else None
        ),
        "samples": len(true_labels),
    }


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
            float(np.median(delays)) if delays else None
        ),
        "p90_acknowledgement_minutes": (
            float(np.percentile(delays, 90)) if delays else None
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
