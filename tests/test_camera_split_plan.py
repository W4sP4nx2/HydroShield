from pathlib import Path

import numpy as np
import pytest

from hydroshield.evaluation.camera_split_plan import plan_split_quarantine
from hydroshield.evaluation.camera_split_similarity import ReviewFrame


def frame(group: str, split: str) -> ReviewFrame:
    return ReviewFrame(Path("unused"), "0" * 64, split, group, 0, np.zeros((1, 1, 3)))


def test_preview_keeps_existing_groups_whole_and_follows_transitive_candidates():
    frames = {
        "t1": frame("train-1", "train"),
        "c1": frame("cal-1", "calibration"),
        "x1": frame("test-1", "test"),
        "x2": frame("test-1", "test"),
        "x3": frame("test-2", "test"),
    }
    screen = {
        "manifest_sha256": "a" * 64,
        "datasets": ["fixture"],
        "maximum_dhash_distance": 2,
        "pairs": [
            {"left_group": "train-1", "right_group": "cal-1", "dhash_distance": 1},
            {"left_group": "cal-1", "right_group": "test-1", "dhash_distance": 2},
        ],
    }
    report = plan_split_quarantine(screen, frames)
    assert report["training_permitted"] is False
    assert report["thresholds"][0]["profiles"]["preserve_training"]["quarantine_groups"] == []
    one_bit = report["thresholds"][1]["profiles"]["preserve_training"]
    assert one_bit["retained"]["test"] == {"frames": 3, "groups": 2}
    assert report["thresholds"][1]["profiles"]["preserve_test"]["remaining_flagged_pairs_within_screen"] == 1
    two_bits = report["thresholds"][2]
    assert two_bits["largest_component_groups"] == 3
    assert two_bits["largest_component_frames"] == 4
    train = two_bits["profiles"]["preserve_training"]
    assert train["quarantine_groups"] == [
        {"group_id": "cal-1", "split": "calibration", "sample_ids": ["c1"]},
        {"group_id": "test-1", "split": "test", "sample_ids": ["x1", "x2"]},
    ]
    assert train["retained"]["test"] == {"frames": 1, "groups": 1}
    assert train["empty_roles"] == ["calibration"]
    test = two_bits["profiles"]["preserve_test"]
    assert test["quarantined"]["train"] == {"frames": 1, "groups": 1}
    assert test["retained"]["test"] == {"frames": 3, "groups": 2}
    for profile in two_bits["profiles"].values():
        assert profile["remaining_flagged_pairs_at_threshold"] == 0


def test_preview_rejects_an_existing_group_split_across_roles():
    with pytest.raises(ValueError, match="frozen group already crosses"):
        plan_split_quarantine({}, {
            "left": frame("same", "train"),
            "right": frame("same", "test"),
        })
