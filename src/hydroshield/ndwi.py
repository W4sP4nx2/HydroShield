from __future__ import annotations

import numpy as np


def normalized_difference(
    positive_band: np.ndarray,
    negative_band: np.ndarray,
    eps: float = 1e-6,
) -> np.ndarray:
    """Compute a normalized difference index while preserving invalid pixels."""
    positive = np.asarray(positive_band, dtype=np.float32)
    negative = np.asarray(negative_band, dtype=np.float32)
    if positive.shape != negative.shape:
        raise ValueError("bands must have the same shape")
    denominator = positive + negative
    result = np.full(positive.shape, np.nan, dtype=np.float32)
    valid = np.isfinite(positive) & np.isfinite(negative) & (np.abs(denominator) > eps)
    result[valid] = (positive[valid] - negative[valid]) / denominator[valid]
    return np.clip(result, -1.0, 1.0)


def ndwi(green: np.ndarray, nir: np.ndarray) -> np.ndarray:
    """McFeeters-style open-water NDWI: (green - NIR) / (green + NIR)."""
    return normalized_difference(green, nir)


def mndwi(green: np.ndarray, swir: np.ndarray) -> np.ndarray:
    """Modified NDWI: (green - SWIR) / (green + SWIR)."""
    return normalized_difference(green, swir)


def threshold_water(index: np.ndarray, threshold: float = 0.0) -> np.ndarray:
    values = np.asarray(index, dtype=np.float32)
    return np.isfinite(values) & (values > threshold)
