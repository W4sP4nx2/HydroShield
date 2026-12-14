from pathlib import Path

import numpy as np
import pytest

from hydroshield.evaluation.batadal_replay import (
    evaluate_screen,
    read_series,
    score_positive_windows,
    sustained_reviews,
)


def test_review_confirms_without_backdating_or_reopening_a_sustained_run():
    confirmed, starts = sustained_reviews(np.array([3, 4, 5, 2, 4, 2, 4, 4, 4]), threshold=2)
    assert confirmed.tolist() == [False, True, True, False, False, False, False, True, True]
    assert starts.tolist() == [1, 7]


def test_unknown_hours_split_positive_windows_and_keep_their_review_uncredited():
    flags = np.array([1, 1, -999, 1, 1, -999, 1])
    metrics = score_positive_windows(flags, np.array([1, 2, 4, 5]))
    assert metrics == {
        "labelled_positive_windows": 3,
        "detected_windows": 2,
        "missed_windows": 1,
        "positive_window_recall": 2 / 3,
        "delays_hours_from_first_known_positive": [1, 1],
        "median_delay_hours_among_detected_windows": 1,
    }
    assert score_positive_windows(np.array([-999]), np.array([0]))["positive_window_recall"] is None


def test_named_source_with_different_bytes_is_rejected(tmp_path: Path):
    source = tmp_path / "BATADAL_dataset03.csv"
    source.write_bytes(b"a replacement table")
    with pytest.raises(ValueError, match="registered source digest"):
        read_series(source)


def test_false_review_rate_counts_only_complete_assured_normal_days():
    normal_holdout = np.r_[[2, 2], np.zeros(46)]
    diagnostic = np.array([2, 2, 0, 2, 2])
    labels = np.array([-999, -999, -999, 1, 1])
    score = evaluate_screen(np.zeros(24), normal_holdout, diagnostic, labels)
    normal = score["normal_evaluation"]
    assert normal["eligible_simulated_network_days"] == 2
    assert normal["false_review_starts"] == 1
    assert normal["false_reviews_per_eligible_network_day"] == 0.5
    partial = score["partially_labelled_diagnostic"]
    assert partial["review_starts_on_unknown_hours"] == 1
    assert partial["review_starts_on_known_positive_hours"] == 1
    assert partial["detected_windows"] == 1
    assert partial["precision_and_f1"] is None
