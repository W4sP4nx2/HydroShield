"""How sure a score is: intervals for shares, rates and image scores, and a paired test of two methods on the same images.

Counts per image are (true positive, false positive, false negative) pixels of water.
"""

from __future__ import annotations

from math import sqrt

import numpy as np
from scipy import stats

ROUNDS, SEED = 10_000, 42
Z = 1.959963984540054  # 95%, two sides.


def wilson(hits: int, total: int) -> tuple[float, float]:
    """95% interval for a share. It stays between 0 and 1 and works for small counts."""
    if not 0 <= hits <= total or not total:
        raise ValueError("hits must lie between 0 and total")
    share, extra = hits / total, Z * Z / total
    middle = (share + extra / 2) / (1 + extra)
    half = Z / (1 + extra) * sqrt(share * (1 - share) / total + extra / total / 4)
    return max(0., middle - half), min(1., middle + half)


def poisson_rate(count: int, days: float) -> tuple[float, float]:
    """Exact 95% interval for events per day (Garwood)."""
    if count < 0 or days <= 0:
        raise ValueError("count and days must be positive")
    low = stats.chi2.ppf(.025, 2 * count) / 2 if count else 0.
    return float(low / days), float(stats.chi2.ppf(.975, 2 * count + 2) / 2 / days)


def scores(counts: np.ndarray) -> np.ndarray:
    """IoU, precision and recall from the summed pixels. The last axis holds the three counts."""
    hit, false, missed = np.moveaxis(np.asarray(counts, float), -1, 0)
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.stack([hit / (hit + false + missed), hit / (hit + false), hit / (hit + missed)], -1)


def resampled(images: int, rounds: int = ROUNDS) -> np.ndarray:
    """Which images each round draws, with replacement."""
    return np.random.default_rng(SEED).integers(0, images, (rounds, images))


def image_intervals(counts: np.ndarray) -> dict[str, dict[str, float]]:
    """Pooled scores with 95% bootstrap intervals over whole images, because pixels of one image are not independent."""
    counts = np.asarray(counts)
    drawn = scores(counts[resampled(len(counts))].sum(1))
    low, high = np.nanpercentile(drawn, [2.5, 97.5], axis=0)
    return {name: {"value": float(value), "low": float(a), "high": float(b)}
            for name, value, a, b in zip(("iou", "precision", "recall"), scores(counts.sum(0)), low, high, strict=True)}


def paired(first: np.ndarray, second: np.ndarray) -> dict[str, float | int]:
    """Compare two methods on the same images. A positive difference favours the first one.

    The scores are bounded, skewed and come in pairs, so this uses Wilcoxon's signed-rank test and not a t-test.
    Images without labelled water are left out of the per-image scores, because their IoU says nothing.
    """
    first, second = np.asarray(first), np.asarray(second)
    if first.shape != second.shape:
        raise ValueError("both methods need the same images")
    rows = resampled(len(first))
    pooled = scores(first[rows].sum(1))[:, 0] - scores(second[rows].sum(1))[:, 0]
    wet = first[:, 0] + first[:, 2] > 0
    a, b = (scores(item[wet])[:, 0] for item in (first, second))
    gap = a - b
    middle = np.percentile(np.median(gap[resampled(len(gap))], axis=1), [2.5, 97.5])
    found = stats.wilcoxon(gap, zero_method="pratt") if np.any(gap) else None
    return {"images": len(first), "images_with_water": int(wet.sum()),
            "pooled_iou_difference": float(scores(first.sum(0))[0] - scores(second.sum(0))[0]),
            "pooled_low": float(np.percentile(pooled, 2.5)), "pooled_high": float(np.percentile(pooled, 97.5)),
            "median_image_difference": float(np.median(gap)), "median_low": float(middle[0]), "median_high": float(middle[1]),
            "first_better": int((gap > 0).sum()), "second_better": int((gap < 0).sum()), "equal": int((gap == 0).sum()),
            "wilcoxon_statistic": float(found.statistic) if found else 0., "wilcoxon_p": float(found.pvalue) if found else 1.}


def spread(counts: np.ndarray) -> dict[str, float]:
    """Median, middle half and range of the score of each image that has labelled water."""
    counts = np.asarray(counts)
    each = scores(counts[counts[:, 0] + counts[:, 2] > 0])[:, 0]
    return dict(zip(("min", "q1", "median", "q3", "max"), map(float, np.percentile(each, [0, 25, 50, 75, 100])), strict=True))
