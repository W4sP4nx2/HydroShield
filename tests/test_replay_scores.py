"""The replay scores describe one source at a time, never use invented limits and show three states only."""

from pathlib import Path

import numpy as np
import pytest
from pydantic import ValidationError

from hydroshield.evaluation import replay_scores as scores
from hydroshield.evaluation.batadal_replay import count_states, replay
from hydroshield.evaluation.replay_scores import Band, BandsNotSupplied, ReviewState, SiteBands, load_bands

DATA = Path(__file__).resolve().parents[2] / "HydroShield-data/data/raw/batadal"


def test_shipped_bands_are_empty_placeholders():
    bands = load_bands()
    assert bands.site_id is None and not any(band.supplied for group in bands.sources.values() for band in group.values())
    signals = bands.sources["online_sensors"]
    assert (signals["chlorine_residual"].penalty, signals["turbidity"].penalty) == ("two_sided", "one_sided_high")
    for band in signals.values():
        with pytest.raises(BandsNotSupplied):
            scores.excursion(np.array([1.0]), band)


def test_chlorine_counts_both_sides_and_turbidity_only_the_high_side():
    values = np.array([0.0, 2.0, 5.0])  # Made-up limits: this tests the arithmetic only.
    assert scores.excursion(values, Band(unit="x", penalty="two_sided", lower=1, upper=3)).tolist() == [1, 0, 2]
    assert scores.excursion(values, Band(unit="x", penalty="one_sided_high", upper=3)).tolist() == [0, 0, 2]


@pytest.mark.parametrize("change", [
    {"penalty": "one_sided_high", "lower": 1, "upper": 3}, {"penalty": "two_sided", "lower": 3, "upper": 1},
    {"penalty": "two_sided", "lower": 1, "upper": 3, "tolerance": 2}])
def test_a_wrong_band_is_refused(change):
    with pytest.raises(ValidationError):
        Band(unit="x", **change)


def test_limits_need_a_site_and_a_document():
    group = {"online_sensors": {"turbidity": {"unit": "NTU", "penalty": "one_sided_high", "upper": 3}}}
    with pytest.raises(ValidationError, match="document"):
        SiteBands(version=1, site_id="a", basis_document=None, sources=group)


def test_sources_are_never_scored_together():
    scaled = np.array([[1.0, 3.0]])
    assert scores.weighted_mse(scaled, ["iot", "iot"]).tolist() == [5]
    with pytest.raises(ValueError, match="one data source"):
        scores.weighted_mse(scaled, ["iot", "scada"])


def test_huber_is_squared_near_zero_and_linear_far_out():
    assert scores.huber(np.array([[1.0]]), 2).tolist() == [0.5] and scores.huber(np.array([[-10.0]]), 2).tolist() == [18]
    assert scores.rmse(np.array([[3.0, 4.0]])) == pytest.approx(12.5**0.5)


def test_only_three_states_and_one_high_hour_is_not_a_review():
    readings = np.array([[1.0], [1.0], [1.0], [np.nan], [1.0]])
    assert count_states(readings, np.array([9, 0, 9, 9, 0]), 5) == {"Normal": 4, "Needs human review": 0, "Sensor degraded": 1}
    assert count_states(readings[:3], np.array([0, 9, 9]), 5)["Needs human review"] == 1
    assert {state.value for state in ReviewState} == {"Normal", "Needs human review", "Sensor degraded"}


@pytest.mark.skipif(not DATA.is_dir(), reason="The public BATADAL files are not on this computer")
def test_replay_report_keeps_the_deviation_check_beside_every_new_score():
    report = replay(DATA)
    assert set(report["screens"]) == {"maximum_robust_deviation", "pca_reconstruction_residual", "weighted_mse", "huber"}
    assert report["method"]["persistence_hours"] == 2 and report["field_actions"] == 0
    assert report["site_band_excursions"]["status"] == "NOT_SCORED" and report["site_band_excursions"]["label"] == scores.EXCURSION
    assert sum(report["review_states"]["normal_evaluation_hours"].values()) == 46 * 24
    for name, screen in report["screens"].items():
        found = screen["partially_labelled_diagnostic"]
        print(name, screen["normal_evaluation"]["false_review_starts"], found["detected_windows"], found["labelled_positive_windows"],
              found["total_review_starts"], found["median_delay_hours_among_detected_windows"])
    print(report["descriptive_residual"], report["review_states"])
