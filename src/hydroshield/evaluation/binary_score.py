"""Binary pixel scores, using the reference labels as matrix rows."""

from collections.abc import Mapping

import numpy as np

from .metrics import confusion_counts, metrics_from_counts

COUNT_KEYS = ("true_negative", "false_positive", "false_negative", "true_positive", "valid_pixels")


def score_counts(record: Mapping) -> dict:
    counts = {key: record[key] for key in COUNT_KEYS}
    if any(type(v) is not int or v < 0 for v in counts.values()):
        raise ValueError("counts must be non-negative integers")
    tn, fp, fn, tp, total = counts.values()
    if tn + fp + fn + tp != total or total == 0:
        raise ValueError("nonempty support must equal the four matrix cells")
    return {
        "rows": "reference",
        "columns": "prediction",
        "order": ["non_water", "water"],
        "confusion_matrix": [[tn, fp], [fn, tp]],
        "pixel_accuracy": (tn + tp) / total,
        **metrics_from_counts(counts),
    }


def score_pixels(truth: np.ndarray, predicted: np.ndarray) -> dict:
    if truth.ndim != 2 or truth.shape != predicted.shape:
        raise ValueError("mask and prediction must be aligned 2D rasters")
    if not np.isin(truth, [0, 1, 255]).all() or not np.isin(predicted, [0, 1]).all():
        raise ValueError("expected binary 0/1 and optional 255 in the reference only")
    return {
        **score_counts(confusion_counts(truth, predicted)),
        "ignored_pixels": int(np.count_nonzero(truth == 255)),
    }
