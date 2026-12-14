from __future__ import annotations

import math

import numpy as np
import pytest

from hydroshield.satellite_context import (
    change_from_baseline,
    cross_sensor_gap,
    precipitation_accumulation,
    robust_anomaly,
    water_fraction,
)


def test_precipitation_accumulation_exposes_missing_intervals() -> None:
    result = precipitation_accumulation(
        np.asarray([2.0, 4.0, np.nan, -1.0]),
        np.asarray([0.5, 0.5, 0.5, 0.5]),
    )
    assert result.value == pytest.approx(3.0)
    assert result.valid_count == 2
    assert result.expected_count == 4
    assert result.valid_fraction == pytest.approx(0.5)


def test_precipitation_accumulation_requires_matching_steps() -> None:
    with pytest.raises(ValueError, match="same shape"):
        precipitation_accumulation(np.ones(2), np.ones(3))


def test_water_fraction_uses_quality_approved_denominator() -> None:
    result = water_fraction(
        np.asarray([[0.6, -0.2], [np.nan, 0.8]]),
        np.asarray([[True, True], [True, False]]),
        threshold=0.0,
    )
    assert result.fraction == pytest.approx(0.5)
    assert result.water_pixels == 1
    assert result.valid_pixels == 2
    assert result.expected_pixels == 4
    assert result.valid_fraction == pytest.approx(0.5)


def test_water_fraction_rejects_non_finite_threshold() -> None:
    with pytest.raises(ValueError, match="finite"):
        water_fraction(np.ones(2), np.ones(2, dtype=bool), threshold=np.nan)


def test_robust_anomaly_and_change_use_frozen_baseline() -> None:
    baseline = np.asarray([1.0, 2.0, 3.0, 4.0, 100.0])
    assert robust_anomaly(6.0, baseline) == pytest.approx(3.0 / (1.4826 * 1.0))
    assert change_from_baseline(6.0, baseline) == pytest.approx(3.0)


def test_robust_anomaly_is_undefined_when_mad_is_zero() -> None:
    assert math.isnan(robust_anomaly(2.0, np.asarray([1.0, 1.0, 1.0])))


def test_cross_sensor_gap_is_diagnostic_and_missingness_preserving() -> None:
    assert cross_sensor_gap(0.6, 0.35) == pytest.approx(0.25)
    assert math.isnan(cross_sensor_gap(np.nan, 0.35))
