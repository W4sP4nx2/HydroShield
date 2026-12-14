"""Group-aware binary metrics for environmental performance slices."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

import numpy as np


@dataclass(frozen=True)
class BinarySliceMetric:
    group: str
    count: int
    positives: int
    negatives: int
    recall: float
    false_positive_rate: float
    error_rate: float


def _safe_ratio(numerator: int, denominator: int) -> float:
    return float(numerator / denominator) if denominator else float("nan")


def binary_slice_metrics(
    targets: Sequence[int],
    predictions: Sequence[int],
    groups: Sequence[str],
) -> tuple[BinarySliceMetric, ...]:
    """Report confusion-derived metrics for each observed group.

    Undefined rates remain NaN when a slice lacks the required class.  This is
    deliberate: a missing denominator must not be converted into a perfect score.
    """

    truth = np.asarray(targets, dtype=np.int64)
    predicted = np.asarray(predictions, dtype=np.int64)
    group_values = np.asarray(groups, dtype=str)
    if truth.ndim != 1 or predicted.ndim != 1 or group_values.ndim != 1:
        raise ValueError("targets, predictions and groups must be one-dimensional")
    if not (len(truth) == len(predicted) == len(group_values)):
        raise ValueError("targets, predictions and groups must have equal length")
    if len(truth) == 0:
        raise ValueError("at least one observation is required")
    if not set(np.unique(truth)).issubset({0, 1}) or not set(
        np.unique(predicted)
    ).issubset({0, 1}):
        raise ValueError("targets and predictions must be binary")

    output = []
    for group in sorted(np.unique(group_values)):
        selected = group_values == group
        y = truth[selected]
        p = predicted[selected]
        positives = int(np.sum(y == 1))
        negatives = int(np.sum(y == 0))
        true_positive = int(np.sum((y == 1) & (p == 1)))
        false_positive = int(np.sum((y == 0) & (p == 1)))
        errors = int(np.sum(y != p))
        output.append(
            BinarySliceMetric(
                group=str(group),
                count=int(selected.sum()),
                positives=positives,
                negatives=negatives,
                recall=_safe_ratio(true_positive, positives),
                false_positive_rate=_safe_ratio(false_positive, negatives),
                error_rate=_safe_ratio(errors, int(selected.sum())),
            )
        )
    return tuple(output)


def finite_metric_gap(
    slices: Sequence[BinarySliceMetric],
    metric: str,
) -> float:
    """Return maximum minus minimum for a declared finite slice metric."""

    if metric not in {"recall", "false_positive_rate", "error_rate"}:
        raise ValueError("unsupported slice metric")
    values = np.asarray([getattr(item, metric) for item in slices], dtype=np.float64)
    finite = values[np.isfinite(values)]
    if finite.size < 2:
        return float("nan")
    return float(finite.max() - finite.min())
