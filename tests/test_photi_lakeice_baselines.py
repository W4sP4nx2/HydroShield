from collections import Counter

import numpy as np
from PIL import Image

from hydroshield.evaluation.photi_lakeice_audit import PALETTE
from hydroshield.evaluation.photi_lakeice_baselines import (
    _empty_rule_counts,
    _score_frame,
    _summary,
    _water_mask,
)


def _label(*colors):
    array = np.array([[PALETTE[color] for color in colors]], dtype=np.uint8)
    return Image.fromarray(array)


def test_exact_palette_scores_only_liquid_water_ice_and_snow():
    truth, status = _water_mask(_label("liquid_water", "ice", "snow", "outside_lake", "clutter"))
    np.testing.assert_array_equal(truth, [[1, 0, 0, 255, 255]])
    assert status == "liquid_water_present"
    assert _water_mask(_label("outside_lake", "clutter")) == (None, "no_scored_lake_surface")
    assert _water_mask(Image.new("L", (2, 1))) == (None, "non_rgb_masks")
    off_palette = _label("ice", "snow")
    off_palette.putpixel((0, 0), (0, 0, 254, 255))
    assert _water_mask(off_palette) == (None, "frames_with_unmapped_rgba")


def test_dry_false_positive_rates_use_distinct_denominators():
    rules = _empty_rule_counts()
    target, status = _water_mask(_label("ice", "snow", "outside_lake"))
    assert status == "no_liquid_water_with_ice_or_snow"
    rgb = np.array([[[0, 0, 20], [25, 25, 25], [0, 0, 40]]], dtype=np.uint8)
    _score_frame(rgb, target, True, rules)
    _score_frame(np.zeros_like(rgb), target, True, rules)
    wet, _ = _water_mask(_label("liquid_water", "snow", "clutter"))
    _score_frame(rgb, wet, False, rules)
    results = _summary(Counter(liquid_water_present=1, no_liquid_water_with_ice_or_snow=2), rules)
    blue = results["rules"]["blue_dominance"]
    assert blue["water_iou"] == 0.5
    assert blue["dry_frames"] == 2
    assert blue["dry_false_positive_frames"] == 1
    assert blue["dry_valid_pixels"] == 4
    assert blue["dry_false_positive_pixels"] == 1
    assert blue["dry_scene_false_positive_rate"] == 0.5
    assert blue["dry_pixel_false_positive_rate"] == 0.25
    missing = _summary(Counter(non_rgb_masks=1), _empty_rule_counts())
    assert missing["rules"]["blue_dominance"]["dry_scene_false_positive_rate"] is None
