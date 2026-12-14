from hashlib import sha256
from math import nextafter

import pytest

from hydroshield.camera_confidence import (
    ScoredFrame,
    evaluate_event_threshold,
    fit_event_threshold,
    prediction_set,
)


def scored_frame(sample, event, probability, *, label="non_water", camera="east"):
    def digest(kind):
        return sha256(f"{kind}:{sample}".encode()).hexdigest()

    return ScoredFrame(
        capture_record_id=sample,
        label=label,
        label_adjudication_id=f"review-{sample}",
        event_id=event,
        capture_sequence_id=f"sequence-{event}-{camera}",
        duplicate_group_id=f"duplicates-{sample}",
        camera_id=camera,
        frame_sha256=digest("frame"),
        native_rgb_sha256=digest("native-rgb"),
        serving_rgb_sha256=digest("serving-rgb"),
        water_probability=probability,
    )


def test_fit_takes_one_worst_frame_score_per_calibration_event():
    calibration = [
        *(scored_frame(f"cal-a-{index}", "cal-a", 0.02) for index in range(4)),
        scored_frame("cal-a-hard", "cal-a", 0.1, label="water"),
        scored_frame("cal-b-0", "cal-b", 0.2),
        scored_frame("cal-c-0", "cal-c", 0.3),
    ]
    fitted = fit_event_threshold(calibration, alpha=0.25)
    assert fitted.status == "FITTED"
    assert (fitted.events, fitted.rank, fitted.qhat) == (3, 3, 0.9)
    # Treating the seven frames as independent would incorrectly choose 0.3.
    pooled_scores = sorted(
        1 - frame.water_probability if frame.label == "water" else frame.water_probability
        for frame in calibration
    )
    assert pooled_scores[5] == 0.3
    reordered = fit_event_threshold(list(reversed(calibration)), alpha=0.25)
    assert (reordered.events, reordered.rank, reordered.qhat) == (3, 3, 0.9)


def test_exact_rank_does_not_round_up_an_integral_quantile():
    calibration = [
        scored_frame(f"cal-frame-{index}", f"cal-event-{index}", score)
        for index, score in enumerate((0.10, 0.20, 0.30, 0.40, 0.50, 0.60, 0.70, 0.80, 0.90))
    ]
    fitted = fit_event_threshold(calibration, alpha=0.70)
    assert (fitted.events, fitted.rank, fitted.qhat) == (9, 3, 0.30)


@pytest.mark.parametrize(
    ("events", "largest_score", "qhat", "status"),
    [
        pytest.param(18, 0.2, 1.0, "HOLD_INSUFFICIENT_EVENTS", id="rank-exceeds-support"),
        pytest.param(19, 0.2, 0.2, "FITTED", id="first-finite-rank"),
        pytest.param(19, 1.0, 1.0, "HOLD_VACUOUS_THRESHOLD", id="full-set-at-finite-rank"),
    ],
)
def test_calibration_distinguishes_insufficient_support_and_a_fitted_full_set(
    events, largest_score, qhat, status,
):
    calibration = [
        scored_frame(f"cal-frame-{index}", f"cal-event-{index}", 0.1)
        for index in range(events - 1)
    ]
    calibration.append(scored_frame("cal-frame-final", "cal-event-final", largest_score))
    fitted = fit_event_threshold(calibration, alpha=0.05)
    assert (fitted.events, fitted.rank, fitted.qhat, fitted.status) == (events, 19, qhat, status)


@pytest.mark.parametrize(
    ("probability", "qhat", "expected"),
    [
        (0.0, 0.0, ("non_water",)),
        (1.0, 0.0, ("water",)),
        (0.5, 0.2, ()),
        (0.5, 0.5, ("non_water", "water")),
        (0.4, 1.0, ("non_water", "water")),
        (1e-12, 1e-12, ("non_water",)),
        (1e-12, nextafter(1e-12, 0.0), ()),
    ],
)
def test_prediction_set_respects_binary_edges_and_inclusive_ties(probability, qhat, expected):
    assert prediction_set(probability, qhat) == expected


@pytest.mark.parametrize(
    ("probability", "qhat"),
    [(-0.1, 0.2), (0.5, float("nan")), (float("inf"), 0.6), (0.5, 1.01)],
)
def test_prediction_set_rejects_invalid_scores(probability, qhat):
    with pytest.raises(ValueError):
        prediction_set(probability, qhat)


def test_evaluation_distinguishes_joint_event_coverage_and_accepted_error():
    holdout = [
        scored_frame("a-covered", "test-a", 0.9, label="water"),
        scored_frame("a-wrong", "test-a", 0.1, label="water", camera="west"),
        scored_frame("b-covered", "test-b", 0.5),
    ]
    report = evaluate_event_threshold(holdout, qhat=0.6)
    assert report["frames"] == {
        "count": 3,
        "covered": 2,
        "singleton": 2,
        "wrong_singleton": 1,
        "coverage": 2 / 3,
        "singleton_rate": 2 / 3,
        "review_rate": 1 / 3,
        "accepted_error_rate": 1 / 2,
        "empty": 0,
        "both": 1,
    }
    assert report["events"] == {
        "count": 2,
        "all_frames_covered": 1,
        "any_singleton": 1,
        "any_wrong_singleton": 1,
        "coverage": 1 / 2,
        "accepted_error_rate": 1.0,
    }
    assert set(report["by_label"]) == {"non_water", "water"}
    assert set(report["by_camera"]) == {"east", "west"}
    assert report["by_label"]["water"]["frames"]["wrong_singleton"] == 1
    assert report["by_label"]["water"]["events"]["coverage"] == 0.0
    assert report["by_label"]["non_water"]["events"]["accepted_error_rate"] is None
    assert report["by_camera"]["east"]["events"]["coverage"] == 1.0
    assert report["by_camera"]["west"]["events"]["accepted_error_rate"] == 1.0


@pytest.mark.parametrize(
    ("qhat", "coverage", "empty", "both"),
    [(0.2, 0.0, 2, 0), (1.0, 1.0, 0, 2)],
    ids=["all-empty", "all-full"],
)
def test_zero_accepted_support_has_no_conditional_error_rate(qhat, coverage, empty, both):
    holdout = [
        scored_frame("test-a-frame", "test-a", 0.5, label="water"),
        scored_frame("test-b-frame", "test-b", 0.5),
    ]
    report = evaluate_event_threshold(holdout, qhat=qhat)
    frames = report["frames"]
    assert frames["count"] == 2
    assert (frames["empty"], frames["both"]) == (empty, both)
    assert frames["singleton"] == 0
    assert frames["wrong_singleton"] == 0
    assert frames["review_rate"] == 1.0
    assert frames["accepted_error_rate"] is None
    assert frames["coverage"] == coverage
    events = report["events"]
    assert events["count"] == 2
    assert events["any_singleton"] == 0
    assert events["any_wrong_singleton"] == 0
    assert events["accepted_error_rate"] is None
    assert events["coverage"] == coverage


def test_absent_label_slice_has_no_coverage_denominator():
    report = evaluate_event_threshold(
        [scored_frame("test-wet-frame", "test-wet", 0.9, label="water")], qhat=0.3,
    )
    missing = report["by_label"]["non_water"]
    assert missing["frames"]["count"] == missing["events"]["count"] == 0
    assert missing["frames"]["coverage"] is None
    assert missing["events"]["coverage"] is None
    assert missing["frames"]["accepted_error_rate"] is None
    assert missing["events"]["accepted_error_rate"] is None
