"""The intervals and the paired test, against published values and known cases."""

import json
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("scipy")
from hydroshield.evaluation.intervals import image_intervals, paired, poisson_rate, scores, spread, wilson  # noqa: E402


def test_shares_and_rates_match_known_values():
    assert wilson(4, 5) == pytest.approx((.3755, .9638), abs=1e-3)
    assert wilson(0, 5) == pytest.approx((0, .4345), abs=1e-3)
    assert poisson_rate(0, 1) == pytest.approx((0, 3.6889), abs=1e-3)
    assert poisson_rate(3, 12) == pytest.approx((.6187 / 12, 8.7673 / 12), abs=1e-3)


@pytest.mark.parametrize("bad", [(6, 5), (-1, 5), (0, 0)])
def test_an_impossible_share_is_refused(bad):
    with pytest.raises(ValueError):
        wilson(*bad)


def test_pooled_scores_and_their_interval():
    counts = np.array([[8, 1, 1], [0, 0, 10], [50, 5, 5]])
    assert scores(np.array([8, 1, 1])) == pytest.approx([.8, 8 / 9, 8 / 9])
    found = image_intervals(counts)
    assert found["iou"]["value"] == pytest.approx(58 / 80)
    assert found["iou"]["low"] < found["iou"]["value"] < found["iou"]["high"]
    assert found == image_intervals(counts)  # The draw is fixed, so the table can be checked again.


def test_the_pairs_are_compared_image_by_image():
    rng = np.random.default_rng(1)
    water = rng.integers(50, 500, 40)
    good, poor = (np.stack([(water * share).astype(int), np.full(40, 5), water - (water * share).astype(int)], 1) for share in (.9, .6))
    found = paired(good, poor)
    assert found["first_better"] == 40 and found["wilcoxon_p"] < 1e-6 and found["pooled_low"] > 0
    assert paired(poor, good)["pooled_iou_difference"] == pytest.approx(-found["pooled_iou_difference"])
    assert paired(good, good)["wilcoxon_p"] == 1


def test_images_without_water_are_left_out_of_the_image_scores():
    counts = np.array([[8, 1, 1], [0, 0, 0], [0, 30, 0], [5, 5, 0]])
    assert paired(counts, counts)["images_with_water"] == 2
    assert spread(counts)["min"] == .5


def test_the_published_satellite_table_can_be_counted_again():
    """docs/MODEL_RESULTS.md quotes these numbers. They are rebuilt here from the counts of every test image."""
    root = Path(__file__).resolve().parent
    saved = json.loads((root / "fixtures/optical/larger-study.json").read_bytes())
    text = (root.parent / "docs/MODEL_RESULTS.md").read_text(encoding="utf-8")
    assert saved["chosen_on_validation"] == "indices"
    for part in saved["tests"].values():
        for name, rows in part["rows"].items():
            found = image_intervals(np.array(rows))
            assert found["iou"] == pytest.approx(part["scores"][name]["iou"])
            if name in ("MNDWI", "MNDWI, tuned limit", "indices"):
                iou = found["iou"]
                assert f"{iou['value']:.2%} ({iou['low']:.1%} to {iou['high']:.1%})" in text
    usa = saved["tests"]["USA flood"]
    assert not any(key.startswith("USA") for key in saved["tests"]["Bolivia flood"]["images"])
    assert paired(np.array(usa["rows"]["indices"]), np.array(usa["rows"]["MNDWI"])) == pytest.approx(usa["against_mndwi"]["indices"])
