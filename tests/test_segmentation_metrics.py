from datetime import UTC, datetime

import numpy as np

from hydroshield.evaluation.evaluator import (
    EvaluationAccumulator,
    evaluate_sample,
    target_boundary_summary,
)
from hydroshield.evaluation.metrics import (
    boundary_metrics,
    calibration_error,
    conformal_metrics,
    has_target_boundary,
    segmentation_metrics,
    waterline_error,
)
from hydroshield.evaluation.pilot_times import (
    _percentile,
    acknowledgement_time_summary,
    false_reviews_per_station_day,
)


def water_mask(start: int, size: int = 12) -> np.ndarray:
    mask = np.zeros((size, size), dtype=np.uint8)
    mask[start:, :] = 1
    return mask


def test_perfect_mask_has_perfect_overlap_and_boundary() -> None:
    truth = water_mask(6)
    result = evaluate_sample(truth, truth, boundary_tolerance=0)
    assert result["water_iou"] == 1.0
    assert result["mean_iou"] == 1.0
    assert result["boundary_f1"] == 1.0
    assert result["mean_absolute_waterline_error_px"] == 0.0


def test_ignore_pixels_are_excluded_from_overlap() -> None:
    truth = np.asarray([[1, 255], [0, 0]], dtype=np.uint8)
    prediction = np.asarray([[1, 1], [0, 0]], dtype=np.uint8)
    result = segmentation_metrics(truth, prediction)
    assert result["water_iou"] == 1.0
    assert result["valid_pixels"] == 3


def test_boundary_tolerance_accepts_one_pixel_shift() -> None:
    truth = water_mask(6)
    shifted = water_mask(7)
    result = boundary_metrics(truth, shifted, tolerance=1)
    assert result["boundary_f1"] == 1.0


def test_empty_boundaries_are_reported_as_undefined() -> None:
    empty = np.zeros((8, 8), dtype=np.uint8)
    result = boundary_metrics(empty, empty)
    assert result["boundary_f1"] is None


def test_target_boundary_checkpoint_order_uses_a_fixed_reference_roster() -> None:
    wet = water_mask(6)
    dry = np.zeros_like(wet)
    clean_reference = EvaluationAccumulator(boundary_tolerance=0)
    missed_reference = EvaluationAccumulator(boundary_tolerance=0)
    clean_reference.add("wet-a", wet, wet)
    clean_reference.add("wet-b", wet, wet)
    missed_reference.add("wet-a", wet, wet)
    miss = missed_reference.add("wet-b", wet, dry)
    for sample_id in ("dry-a", "dry-b", "dry-c"):
        clean_reference.add(sample_id, dry, wet)
        missed_reference.add(sample_id, dry, dry)

    assert has_target_boundary(wet)
    assert not has_target_boundary(dry)
    assert miss["target_boundary_pixels"] > 0
    assert miss["predicted_boundary_pixels"] == 0
    assert miss["boundary_f1"] == 0.0
    assert clean_reference.summary()["macro"]["mean_boundary_f1"] == 0.4
    assert missed_reference.summary()["macro"]["mean_boundary_f1"] == 0.5
    assert target_boundary_summary(clean_reference.samples) == {
        "mean_boundary_f1": 1.0,
        "sample_ids": ["wet-a", "wet-b"],
        "scored_without_target_samples": 3,
        "predicted_without_target_samples": 3,
    }
    assert target_boundary_summary(missed_reference.samples) == {
        "mean_boundary_f1": 0.5,
        "sample_ids": ["wet-a", "wet-b"],
        "scored_without_target_samples": 3,
        "predicted_without_target_samples": 0,
    }


def test_target_boundary_score_is_unavailable_without_reference_support() -> None:
    wet = water_mask(6)
    dry = np.zeros_like(wet)
    ignored = np.full_like(wet, 255)
    occluded = wet.copy()
    occluded[5:7] = 255
    assert not has_target_boundary(ignored)
    assert not has_target_boundary(occluded)

    accumulator = EvaluationAccumulator(boundary_tolerance=0)
    accumulator.add("dry", dry, wet)
    accumulator.add("ignored", ignored, wet)
    accumulator.add("occluded", occluded, dry)
    assert target_boundary_summary(accumulator.samples) == {
        "mean_boundary_f1": None,
        "sample_ids": [],
        "scored_without_target_samples": 2,
        "predicted_without_target_samples": 1,
    }


def test_waterline_error_counts_missing_columns() -> None:
    truth = water_mask(4, size=8)
    prediction = water_mask(6, size=8)
    prediction[:, 0] = 0
    result = waterline_error(truth, prediction)
    assert result["mean_absolute_waterline_error_px"] == 2.0
    assert result["reference_columns"] == 8
    assert result["missed_columns"] == 1


def test_calibration_metrics_for_certain_correct_predictions() -> None:
    truth = np.asarray([[0, 1]], dtype=np.uint8)
    probability = np.asarray([[0.0, 1.0]], dtype=np.float32)
    result = calibration_error(truth, probability)
    assert result["expected_calibration_error"] == 0.0
    assert result["brier_score"] == 0.0


def test_conformal_metrics_report_review_load_and_coverage() -> None:
    result = conformal_metrics(
        ["water", "non_water", "water"],
        [["water"], ["water", "non_water"], []],
    )
    assert result["coverage"] == 2 / 3
    assert result["singleton_rate"] == 1 / 3
    assert result["rejection_rate"] == 2 / 3
    assert result["accepted_error_rate"] == 0.0


def test_false_reviews_count_unique_review_episode_per_station_day() -> None:
    result = false_reviews_per_station_day(
        station_ids=["station-a", "station-a", "station-a", "station-b"],
        observed_at_utc=[
            "2026-01-01T00:00:00Z",
            "2026-01-01T00:01:00Z",
            "2026-01-02T00:00:00Z",
            "2026-01-01T00:00:00Z",
        ],
        review_ids=["review-1", "review-1", "review-2", None],
        reference_requires_review=[False, False, True, False],
        eligible_station_ids=["station-a", "station-a", "station-b"],
        eligible_dates_utc=["2026-01-01", "2026-01-02", "2026-01-01"],
    )
    assert result["false_review_count"] == 1
    assert result["total_review_count"] == 2
    assert result["station_days"] == 3
    assert result["false_reviews_per_station_day"] == 1 / 3


def test_false_review_denominator_is_not_inferred_from_observation_rows() -> None:
    result = false_reviews_per_station_day(
        station_ids=["station-a"],
        observed_at_utc=["2026-01-01T00:00:00Z"],
        review_ids=["review-1"],
        reference_requires_review=[False],
        eligible_station_ids=["station-a", "station-a"],
        eligible_dates_utc=["2026-01-01", "2026-01-02"],
    )
    assert result["station_days"] == 2
    assert result["false_reviews_per_station_day"] == 0.5


def test_acknowledgement_summary_counts_missing_cases_in_coverage() -> None:
    result = acknowledgement_time_summary(
        case_ids=["case-1", "case-2", "case-3"],
        station_ids=["station-a", "station-a", "station-b"],
        anomaly_onset_utc=[
            "2026-01-01T00:00:00Z",
            "2026-01-01T01:00:00Z",
            "2026-01-01T02:00:00Z",
        ],
        acknowledged_at_utc=[
            "2026-01-01T00:10:00Z",
            "2026-01-01T01:30:00Z",
            None,
        ],
    )
    assert result["median_acknowledgement_minutes"] == 20.0
    assert result["acknowledged_cases"] == 2
    assert result["unacknowledged_cases"] == 1
    assert result["acknowledgement_coverage"] == 2 / 3


def test_fixed_horizon_counts_late_unacknowledged_and_immature_separately() -> None:
    result = acknowledgement_time_summary(
        case_ids=["fast", "slow", "late", "no-ack", "recent"],
        station_ids=["station-a"] * 5,
        anomaly_onset_utc=["2026-01-01T00:00:00Z"] * 4 + ["2026-01-01T01:20:00Z"],
        acknowledged_at_utc=[
            "2026-01-01T00:10:00Z",
            "2026-01-01T01:00:00Z",
            "2026-01-01T01:10:00Z",
            None,
            "2026-01-01T01:25:00Z",
        ],
        acknowledgement_window_minutes=60,
        observation_end_utc=datetime(2026, 1, 1, 1, 30, tzinfo=UTC),
    )
    assert result["median_acknowledgement_minutes"] == 35.0
    assert result["p90_acknowledgement_minutes"] == 55.0
    assert result["slowest_acknowledgement_minutes"] == [60.0, 10.0]
    assert result["acknowledgement_coverage"] == 0.5
    assert result["acknowledged_cases"] == 2
    assert result["unacknowledged_cases"] == 2
    assert result["late_acknowledgement_cases"] == 1
    assert result["no_acknowledgement_record_cases"] == 1
    assert result["pending_followup_cases"] == 1
    assert result["mature_cases"] == 4


def test_acknowledgement_summary_rejects_impossible_time_order() -> None:
    try:
        acknowledgement_time_summary(
            case_ids=["case-1"],
            station_ids=["station-a"],
            anomaly_onset_utc=["2026-01-01T00:10:00Z"],
            acknowledged_at_utc=["2026-01-01T00:05:00Z"],
        )
    except ValueError as exc:
        assert "cannot precede" in str(exc)
    else:
        raise AssertionError("negative acknowledgement delay must be rejected")


def test_accumulator_reports_dry_scene_false_positive_rate() -> None:
    accumulator = EvaluationAccumulator(boundary_tolerance=1)
    dry = np.zeros((8, 8), dtype=np.uint8)
    false_water = dry.copy()
    false_water[4:, :] = 1
    accumulator.add("dry-clean", dry, dry)
    accumulator.add("dry-false", dry, false_water)
    ignored = np.full_like(dry, 255)
    accumulator.add("unscorable", ignored, false_water)
    summary = accumulator.summary()
    assert summary["sample_count"] == 3
    assert summary["fully_ignored_sample_count"] == 1
    assert summary["dry_scene_count"] == 2
    assert summary["dry_scene_false_positive_rate"] == 0.5
    assert summary["macro"]["boundary_f1_defined_samples"] == 1
    assert summary["macro"]["boundary_f1_undefined_samples"] == 2


def test_fully_ignored_cohort_has_no_dry_scene_rate() -> None:
    accumulator = EvaluationAccumulator(ignore_value=7)
    ignored = np.full((8, 8), 7, dtype=np.uint8)
    accumulator.add("unscorable", ignored, np.ones_like(ignored))
    summary = accumulator.summary()
    assert summary["fully_ignored_sample_count"] == 1
    assert summary["dry_scene_count"] == 0
    assert summary["dry_scene_false_positive_rate"] is None


def test_the_percentile_matches_numpy() -> None:
    random = np.random.default_rng(42)
    for size in (1, 2, 3, 10, 57):
        values = random.uniform(0, 600, size).tolist()
        assert _percentile(values, 0.9) == float(np.percentile(values, 90))
