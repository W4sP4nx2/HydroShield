"""Deterministic summaries for public satellite climate context.

The functions in this module operate on already aligned arrays or time steps.
They do not download scenes, classify contamination, or choose operational
thresholds.  Their counts make coverage and missing data visible to callers.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class SatelliteMetric:
    """A scalar satellite summary with an explicit validity denominator."""

    value: float
    valid_count: int
    expected_count: int

    @property
    def valid_fraction(self) -> float:
        if self.expected_count == 0:
            return float("nan")
        return self.valid_count / self.expected_count


@dataclass(frozen=True)
class WaterFraction:
    """Thresholded surface-water fraction and its pixel accounting."""

    fraction: float
    water_pixels: int
    valid_pixels: int
    expected_pixels: int
    threshold: float

    @property
    def valid_fraction(self) -> float:
        if self.expected_pixels == 0:
            return float("nan")
        return self.valid_pixels / self.expected_pixels


def precipitation_accumulation(
    rate_mm_per_hour: np.ndarray,
    duration_hours: np.ndarray,
) -> SatelliteMetric:
    """Integrate non-negative precipitation rates over explicit time steps.

    Invalid or negative rates and non-positive durations are excluded and
    reported through ``valid_count``.  Callers decide whether the resulting
    coverage is sufficient for a named research protocol.
    """

    rate = np.asarray(rate_mm_per_hour, dtype=np.float64)
    duration = np.asarray(duration_hours, dtype=np.float64)
    if rate.shape != duration.shape:
        raise ValueError("rate and duration must have the same shape")
    valid = (
        np.isfinite(rate)
        & np.isfinite(duration)
        & (rate >= 0.0)
        & (duration > 0.0)
    )
    value = float(np.sum(rate[valid] * duration[valid]))
    return SatelliteMetric(value, int(valid.sum()), int(rate.size))


def water_fraction(
    index: np.ndarray,
    quality_mask: np.ndarray,
    *,
    threshold: float,
) -> WaterFraction:
    """Compute water-pixel share only over finite, quality-approved pixels."""

    values = np.asarray(index, dtype=np.float64)
    quality = np.asarray(quality_mask, dtype=bool)
    if values.shape != quality.shape:
        raise ValueError("index and quality_mask must have the same shape")
    if not np.isfinite(threshold):
        raise ValueError("threshold must be finite")
    valid = np.isfinite(values) & quality
    valid_count = int(valid.sum())
    water_count = int(np.sum(values[valid] > threshold))
    fraction = float(water_count / valid_count) if valid_count else float("nan")
    return WaterFraction(
        fraction=fraction,
        water_pixels=water_count,
        valid_pixels=valid_count,
        expected_pixels=int(values.size),
        threshold=float(threshold),
    )


def robust_anomaly(current: float, baseline: np.ndarray) -> float:
    """Return a median/MAD anomaly score, or NaN when scale is unidentified."""

    reference = np.asarray(baseline, dtype=np.float64)
    finite = reference[np.isfinite(reference)]
    if not np.isfinite(current) or finite.size < 3:
        return float("nan")
    median = float(np.median(finite))
    mad = float(np.median(np.abs(finite - median)))
    if mad <= 0.0:
        return float("nan")
    return float((current - median) / (1.4826 * mad))


def change_from_baseline(current: float, baseline: np.ndarray) -> float:
    """Subtract the finite baseline median without implying causality."""

    reference = np.asarray(baseline, dtype=np.float64)
    finite = reference[np.isfinite(reference)]
    if not np.isfinite(current) or finite.size == 0:
        return float("nan")
    return float(current - np.median(finite))


def cross_sensor_gap(first_fraction: float, second_fraction: float) -> float:
    """Absolute disagreement diagnostic for co-registered water fractions."""

    if not np.isfinite(first_fraction) or not np.isfinite(second_fraction):
        return float("nan")
    return float(abs(first_fraction - second_fraction))
