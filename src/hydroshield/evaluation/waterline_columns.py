"""Summarize a water boundary on columns with a known reference."""

from __future__ import annotations

import numpy as np


def first_water_rows(mask: np.ndarray) -> np.ndarray:
    """Return the topmost water pixel per column, using -1 for missing water."""
    if mask.ndim != 2 or not all(mask.shape):
        raise ValueError("expected a nonempty two-dimensional water mask")
    water = mask == 1
    return np.where(water.any(axis=0), np.argmax(water, axis=0), -1)


def waterline_counts(
    reference: np.ndarray, prediction: np.ndarray, *, height: int,
) -> tuple[int, int, float]:
    """Return reference count, prediction count and squared normalized error."""
    if (
        height < 1 or reference.shape != prediction.shape
        or not np.issubdtype(reference.dtype, np.integer)
        or not np.issubdtype(prediction.dtype, np.integer)
        or any((rows < -1).any() or (rows >= height).any() for rows in (reference, prediction))
    ):
        raise ValueError("waterline arrays must share a shape and contain valid row indices or -1")
    eligible = reference >= 0
    found = prediction[eligible] >= 0
    delta = (prediction[eligible].astype(float) - reference[eligible]) / height
    squared = np.where(found, delta * delta, 1.0)
    return int(eligible.sum()), int(found.sum()), float(squared.sum())
