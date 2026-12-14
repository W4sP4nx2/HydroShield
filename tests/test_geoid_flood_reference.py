from hashlib import sha256
from io import BytesIO

import numpy as np
import pandas as pd
import pytest

from hydroshield.pipelines.stage_geoid_flood_reference import select_tiles


def test_catalogue_selection_is_label_free_and_capped_by_activation():
    pytest.importorskip("pyarrow")
    rows = []
    for event, size in (("EMSR001", 6), ("EMSR002", 3)):
        for tile in reversed(range(size)):
            rows.append({
                "event_id": event, "tile_id": 1, "bbox_id": tile, "is_valid": True,
                "split": "train" if tile == 5 else "test", "invalid_pixel_frac": 0.21 if tile == 4 else 0.2,
                "countries": "test country", "utm_crs": "EPSG:32630", "event_time": "2020-01-01T12:00:00",
                "delineation_time_post": "2020-01-03T12:00:00", "s1_pre_products": ["pre"],
                "s1_post_products": ["post"],
            })
    frame = pd.DataFrame(rows)
    catalog = BytesIO()
    frame.to_parquet(catalog, index=False)
    tiles, excluded = select_tiles(catalog.getvalue())
    expected = [f"EMSR001-1-{key}" for key in range(4)]
    assert list(tiles) == sorted(expected, key=lambda tile: sha256(tile.encode()).hexdigest())
    assert excluded == ["EMSR002"]


def test_radar_comparison_keeps_permanent_water_out_of_the_flood_label():
    pytest.importorskip("rasterio")
    from hydroshield.evaluation.geoid_flood_reference import otsu_threshold, score_tile

    pre = np.array([[0.1, 0.001, 0.1], [0.1, np.nan, 0.1]])
    post = np.array([[0.001, 0.001, 0.1], [0.001, 0.001, 0.001]])
    labels = np.array([[2, 1, 0], [255, 2, 2]])
    mapped = np.array([[1, 1, 1], [1, 1, 0]])
    scores = score_tile(pre, post, labels, mapped)
    assert scores["scored_pixels"] == 3
    assert scores["label_pixels"] == {"0": 1, "1": 1, "2": 1}
    surface = scores["counts"]["surface_water"]["fixed_post"]
    flood_post = scores["counts"]["flooded_water"]["fixed_post"]
    flood_transition = scores["counts"]["flooded_water"]["fixed_transition"]
    assert (surface["true_positive"], surface["false_positive"]) == (2, 0)
    assert (flood_post["true_positive"], flood_post["false_positive"]) == (1, 1)
    assert (flood_transition["true_positive"], flood_transition["false_positive"]) == (1, 0)
    with pytest.raises(ValueError, match="nonconstant"):
        otsu_threshold(np.ones(10))
