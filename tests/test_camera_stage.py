from datetime import UTC, datetime, timedelta
from hashlib import sha256

import pytest

from hydroshield.camera_stage import (
    StageLimits,
    StageObservation,
    evaluate_stage_map,
    fit_stage_map,
)


def _observation(number: int, event: str, row_px: float, level_m: float) -> StageObservation:
    stamp = datetime(2026, 1, 1, tzinfo=UTC) + timedelta(minutes=number)
    return StageObservation(
        capture_record_id=f"capture-{number}",
        event_id=event,
        capture_sequence_id=f"sequence-{number}",
        duplicate_group_id=f"duplicate-{number}",
        gauge_reading_id=f"gauge-{number}",
        gauge_observed_at_utc=stamp,
        gauge_level_m=level_m,
        gauge_quality="accepted",
        capture_observed_at_utc=stamp,
        frame_sha256=sha256(f"frame-{number}".encode()).hexdigest(),
        native_rgb_sha256=sha256(f"native-{number}".encode()).hexdigest(),
        serving_rgb_sha256=sha256(f"serving-{number}".encode()).hexdigest(),
        shoreline_row_px=row_px,
    )


def _limits(max_mae_m: float = 0.1, max_abs_error_m: float = 0.2) -> StageLimits:
    return StageLimits(
        min_calibration_events=3,
        min_validation_events=2,
        max_mae_m=max_mae_m,
        max_abs_error_m=max_abs_error_m,
    )


@pytest.fixture
def fitted_map():
    return fit_stage_map([
        _observation(1, "calibration-a", 20.0, 9.0),
        _observation(2, "calibration-b", 30.0, 8.0),
        _observation(3, "calibration-c", 40.0, 7.0),
    ], min_calibration_events=3)


def test_validates_interpolation_on_separate_stage_events(fitted_map):
    assert fitted_map.meters_per_pixel == pytest.approx(0.1)
    assert fitted_map.intercept_m == pytest.approx(11.0)
    assert (fitted_map.min_row_px, fitted_map.max_row_px) == (20.0, 40.0)
    assert fitted_map.calibration_events == 3
    assert fitted_map.stage_at(20.0) == pytest.approx(9.0)
    assert fitted_map.stage_at(25.0) == pytest.approx(8.5)
    assert fitted_map.stage_at(40.0) == pytest.approx(7.0)
    assert fitted_map.stage_at(19.99) is None
    assert fitted_map.stage_at(40.01) is None

    report = evaluate_stage_map(fitted_map, [
        _observation(11, "validation-a", 24.0, 8.6),
        _observation(12, "validation-b", 36.0, 7.4),
    ], limits=_limits())
    assert report.status == "VALIDATED"
    assert not report.failures
    assert report.total_pairs == report.tested_pairs == report.validation_events == 2
    assert report.out_of_range_pairs == 0
    assert report.event_macro_mae_m == pytest.approx(0.0)
    assert report.event_macro_signed_bias_m == pytest.approx(0.0)
    assert report.max_abs_error_m == pytest.approx(0.0)
    assert (report.min_validated_row_px, report.max_validated_row_px) == (24.0, 36.0)


def test_holds_shifted_gauge_datum_even_with_in_range_shorelines(fitted_map):
    report = evaluate_stage_map(fitted_map, [
        _observation(11, "validation-a", 24.0, 9.35),
        _observation(12, "validation-b", 36.0, 8.15),
    ], limits=_limits())
    assert report.status == "HOLD"
    assert {"MAE_ABOVE_LIMIT", "MAX_ERROR_ABOVE_LIMIT"} <= set(report.failures)
    assert report.tested_pairs == report.validation_events == 2
    assert report.out_of_range_pairs == 0
    assert report.event_macro_mae_m == pytest.approx(0.75)
    assert report.event_macro_signed_bias_m == pytest.approx(-0.75)
    assert report.max_abs_error_m == pytest.approx(0.75)
    assert report.min_validated_row_px is report.max_validated_row_px is None


def test_fit_keeps_repeated_frames_from_outweighing_other_events():
    rows = [
        _observation(1, "calibration-a", 10.0, 9.0),
        _observation(2, "calibration-b", 20.0, 7.0),
        _observation(3, "calibration-c", 30.0, 7.0),
    ]
    original = fit_stage_map(rows, min_calibration_events=3)
    repeated = fit_stage_map(rows + [
        _observation(4, "calibration-a", 10.0, 9.0),
        _observation(5, "calibration-a", 10.0, 9.0),
    ], min_calibration_events=3)
    assert repeated.calibration_events == original.calibration_events == 3
    assert original.meters_per_pixel == pytest.approx(0.1)
    assert original.intercept_m == pytest.approx(29.0 / 3.0)
    assert repeated.meters_per_pixel == pytest.approx(original.meters_per_pixel)
    assert repeated.intercept_m == pytest.approx(original.intercept_m)


def test_validation_decision_weights_events_equally(fitted_map):
    report = evaluate_stage_map(fitted_map, [
        _observation(11, "validation-a", 24.0, 8.5),
        _observation(12, "validation-a", 25.0, 8.4),
        _observation(13, "validation-a", 26.0, 8.3),
        _observation(14, "validation-b", 36.0, 7.7),
    ], limits=_limits(max_mae_m=0.18, max_abs_error_m=0.5))
    assert report.tested_pairs == 4
    assert report.validation_events == 2
    assert report.event_macro_mae_m == pytest.approx(0.2)
    assert report.event_macro_signed_bias_m == pytest.approx(-0.1)
    assert report.max_abs_error_m == pytest.approx(0.3)
    assert report.status == "HOLD"
    assert "MAE_ABOVE_LIMIT" in report.failures
    assert "MAX_ERROR_ABOVE_LIMIT" not in report.failures


def test_out_of_range_pairs_stay_visible_and_prevent_validation(fitted_map):
    report = evaluate_stage_map(fitted_map, [
        _observation(11, "validation-a", 24.0, 8.6),
        _observation(12, "validation-b", 36.0, 7.4),
        _observation(13, "validation-c", 45.0, 6.5),
    ], limits=_limits())
    assert report.status == "HOLD"
    assert "VALIDATION_OUTSIDE_FIT_RANGE" in report.failures
    assert (report.total_pairs, report.tested_pairs, report.out_of_range_pairs) == (3, 2, 1)
    assert report.event_macro_mae_m == pytest.approx(0)
    assert report.min_validated_row_px is report.max_validated_row_px is None


def test_no_comparable_pairs_leave_errors_undefined(fitted_map):
    report = evaluate_stage_map(fitted_map, [
        _observation(11, "validation-a", 10.0, 10.0),
        _observation(12, "validation-b", 50.0, 6.0),
    ], limits=_limits())
    assert report.status == "HOLD"
    assert {"VALIDATION_OUTSIDE_FIT_RANGE", "NO_VALIDATED_RANGE"} <= set(report.failures)
    assert (report.total_pairs, report.tested_pairs, report.out_of_range_pairs) == (2, 0, 2)
    assert report.event_macro_mae_m is report.event_macro_signed_bias_m is report.max_abs_error_m is None
    assert report.min_validated_row_px is report.max_validated_row_px is None


def test_exact_validation_at_one_row_leaves_range_unproved(fitted_map):
    report = evaluate_stage_map(fitted_map, [
        _observation(11, "validation-a", 30.0, 8.0),
        _observation(12, "validation-b", 30.0, 8.0),
    ], limits=_limits())
    assert report.status == "HOLD"
    assert "NO_VALIDATED_RANGE" in report.failures
    assert report.event_macro_mae_m == pytest.approx(0.0)
    assert report.min_validated_row_px is report.max_validated_row_px is None


@pytest.mark.parametrize("rows_and_levels", [
    [(20.0, 7.0), (30.0, 8.0), (40.0, 9.0)],
    [(30.0, 9.0), (30.0, 8.0), (30.0, 7.0)],
])
def test_rejects_wrong_physical_sign_and_zero_calibration_span(rows_and_levels):
    rows = [
        _observation(index, f"calibration-{index}", row_px, level_m)
        for index, (row_px, level_m) in enumerate(rows_and_levels, start=1)
    ]
    with pytest.raises(ValueError):
        fit_stage_map(rows, min_calibration_events=3)


def test_calibration_rejects_insufficient_events_even_with_enough_pairs():
    rows = [
        _observation(1, "calibration-a", 20.0, 9.0),
        _observation(2, "calibration-a", 30.0, 8.0),
        _observation(3, "calibration-b", 40.0, 7.0),
    ]
    with pytest.raises(ValueError):
        fit_stage_map(rows, min_calibration_events=3)
