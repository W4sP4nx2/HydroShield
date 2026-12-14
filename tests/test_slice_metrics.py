from __future__ import annotations

import math

import pytest

from hydroshield.evaluation.slice_metrics import binary_slice_metrics, finite_metric_gap


def test_binary_slice_metrics_preserve_counts_and_disparity() -> None:
    metrics = binary_slice_metrics(
        targets=[1, 1, 0, 0, 1, 1, 0, 0],
        predictions=[1, 0, 1, 0, 1, 1, 0, 0],
        groups=["glare"] * 4 + ["clear"] * 4,
    )
    by_group = {item.group: item for item in metrics}
    assert by_group["glare"].recall == pytest.approx(0.5)
    assert by_group["glare"].false_positive_rate == pytest.approx(0.5)
    assert by_group["clear"].recall == pytest.approx(1.0)
    assert finite_metric_gap(metrics, "recall") == pytest.approx(0.5)


def test_undefined_slice_rate_remains_nan() -> None:
    metrics = binary_slice_metrics(
        targets=[1, 1, 0, 0],
        predictions=[1, 0, 0, 1],
        groups=["positive_only", "positive_only", "negative_only", "negative_only"],
    )
    by_group = {item.group: item for item in metrics}
    assert math.isnan(by_group["negative_only"].recall)
    assert math.isnan(by_group["positive_only"].false_positive_rate)


def test_slice_metrics_reject_non_binary_values() -> None:
    with pytest.raises(ValueError, match="binary"):
        binary_slice_metrics([0, 2], [0, 1], ["a", "b"])


def test_gap_requires_supported_metric() -> None:
    metrics = binary_slice_metrics([0, 1], [0, 1], ["a", "b"])
    with pytest.raises(ValueError, match="unsupported"):
        finite_metric_gap(metrics, "accuracy")
