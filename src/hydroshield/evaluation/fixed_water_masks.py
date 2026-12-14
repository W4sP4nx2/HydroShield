"""Fixed segmentation references for camera calibration and held-out evaluation."""

from collections.abc import Iterator

import numpy as np


FIXED_WATER_MASK_RULES = {
    "all_background": "Predict background for every pixel.",
    "all_water": "Predict water for every pixel.",
    "lower_half": "Predict water on rows at or below the input image midpoint.",
    "blue_dominance": "Predict water when blue exceeds both red and green on the 8-bit RGB image.",
}


def fixed_water_masks(rgb: np.ndarray) -> Iterator[tuple[str, np.ndarray]]:
    height, width = rgb.shape[:2]
    shape = height, width
    yield "all_background", np.zeros(shape, dtype=np.uint8)
    yield "all_water", np.ones(shape, dtype=np.uint8)
    yield "lower_half", np.broadcast_to(np.arange(height)[:, None] >= height // 2, shape)
    yield "blue_dominance", (rgb[..., 2] > rgb[..., 0]) & (rgb[..., 2] > rgb[..., 1])
