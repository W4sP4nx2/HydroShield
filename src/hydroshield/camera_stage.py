"""Fit and check an event-weighted camera row to gauge stage mapping."""

from collections import defaultdict
from math import fsum, isfinite
from typing import Annotated, Callable, Literal, Sequence

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from hydroshield.vision_capture import Identifier
from hydroshield.vision_metrics import Sha256

Finite = Annotated[float, Field(allow_inf_nan=False)]
Nonnegative = Annotated[float, Field(ge=0, allow_inf_nan=False)]
Positive = Annotated[float, Field(gt=0, allow_inf_nan=False)]
Revision = Annotated[str, Field(min_length=1, max_length=256, pattern=r"^\S+$")]
StageRole = Literal["calibration", "validation"]


class FrozenStageInput(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)


class StageLimits(FrozenStageInput):
    min_calibration_events: int = Field(ge=2)
    min_validation_events: int = Field(ge=2)
    max_mae_m: Nonnegative
    max_abs_error_m: Nonnegative


class CameraStagePlan(FrozenStageInput):
    schema_version: Literal[1]
    evidence_class: Literal["synthetic_fixture", "target_camera_stage_study"]
    authority_reference: Identifier
    jurisdiction: Identifier
    basin_id: Identifier
    station_id: Identifier
    camera_id: Identifier
    source_revision: Revision
    camera_pose_reference: Identifier
    frame_width_px: int = Field(gt=0)
    frame_height_px: int = Field(ge=3)
    gauge_id: Identifier
    gauge_datum: Identifier
    gauge_source_revision: Revision
    model_sha256: Sha256
    vision_calibration_sha256: Sha256
    calibration_pairs_sha256: Sha256
    validation_pairs_sha256: Sha256
    max_clock_skew_seconds: Nonnegative
    limits: StageLimits
    cpu_threads: int = Field(gt=0)

    @model_validator(mode="after")
    def check_roles(self):
        if self.calibration_pairs_sha256 == self.validation_pairs_sha256:
            raise ValueError("calibration and validation require separate pair rosters")
        return self


class StagePair(FrozenStageInput):
    capture_record_id: Identifier
    event_id: Identifier
    capture_sequence_id: Identifier
    duplicate_group_id: Identifier
    gauge_reading_id: Identifier
    gauge_observed_at_utc: AwareDatetime
    gauge_level_m: Finite
    gauge_quality: Literal["accepted"]


class StageRoster(FrozenStageInput):
    schema_version: Literal[1]
    role: StageRole
    capture_index_sha256: Sha256
    gauge_id: Identifier
    gauge_datum: Identifier
    gauge_source_revision: Revision
    pairs: tuple[StagePair, ...] = Field(min_length=1)


class StageObservation(StagePair):
    capture_observed_at_utc: AwareDatetime
    frame_sha256: Sha256
    native_rgb_sha256: Sha256
    serving_rgb_sha256: Sha256
    shoreline_row_px: Nonnegative


class StageMap(FrozenStageInput):
    meters_per_pixel: Positive
    intercept_m: Finite
    min_row_px: Nonnegative
    max_row_px: Nonnegative
    calibration_events: int = Field(ge=2)

    def stage_at(self, row_px: float) -> float | None:
        if not self.min_row_px <= row_px <= self.max_row_px:
            return None
        stage = self.intercept_m - self.meters_per_pixel * row_px
        if not isfinite(stage):
            raise ValueError("camera stage estimate is nonfinite")
        return stage


class StageEvaluation(FrozenStageInput):
    status: Literal["VALIDATED", "HOLD"]
    total_pairs: int
    tested_pairs: int
    validation_events: int
    tested_events: int
    out_of_range_pairs: int
    event_macro_mae_m: Nonnegative | None
    event_macro_signed_bias_m: Finite | None
    max_abs_error_m: Nonnegative | None
    min_validated_row_px: Nonnegative | None
    max_validated_row_px: Nonnegative | None
    failures: tuple[str, ...]


def _event_mean(
    events: Sequence[Sequence[StageObservation]], value: Callable[[StageObservation], float],
) -> float:
    return fsum(
        fsum(value(row) / len(group) for row in group) / len(events) for group in events
    )


def fit_stage_map(rows: Sequence[StageObservation], *, min_calibration_events: int) -> StageMap:
    """Fit stage = intercept - scale × row with equal weight per event."""
    grouped: dict[str, list[StageObservation]] = defaultdict(list)
    for row in rows:
        grouped[row.event_id].append(row)
    events = list(grouped.values())
    if len(events) < max(2, min_calibration_events):
        raise ValueError("camera stage fit has too few independent calibration events")
    min_row = min(row.shoreline_row_px for row in rows)
    max_row = max(row.shoreline_row_px for row in rows)
    if min_row == max_row:
        raise ValueError("camera stage fit needs a nonzero shoreline row span")

    row_mean = _event_mean(events, lambda row: row.shoreline_row_px)
    level_mean = _event_mean(events, lambda row: row.gauge_level_m)
    row_variance = _event_mean(events, lambda row: (row.shoreline_row_px - row_mean) ** 2)
    covariance = _event_mean(events, lambda row: (
        (row.shoreline_row_px - row_mean) * (row.gauge_level_m - level_mean)
    ))
    scale = -covariance / row_variance if row_variance else 0.0
    if not isfinite(scale) or scale <= 0:
        raise ValueError("camera stage fit requires a finite decreasing stage as shoreline row increases")
    result = StageMap(
        meters_per_pixel=scale, intercept_m=level_mean + scale * row_mean,
        min_row_px=min_row, max_row_px=max_row, calibration_events=len(events),
    )
    result.stage_at(min_row)
    result.stage_at(max_row)
    return result


def evaluate_stage_map(
    fit: StageMap, rows: Sequence[StageObservation], *, limits: StageLimits,
) -> StageEvaluation:
    """Check a frozen map with held-back events and no extrapolation."""
    tested_rows = []
    errors: dict[str, list[float]] = defaultdict(list)
    for row in rows:
        stage = fit.stage_at(row.shoreline_row_px)
        if stage is None:
            continue
        error = stage - row.gauge_level_m
        if not isfinite(error):
            raise ValueError("camera stage validation error is nonfinite")
        tested_rows.append(row.shoreline_row_px)
        errors[row.event_id].append(error)

    tested_events = len(errors)
    mae = bias = worst = None
    if tested_events:
        mae = fsum(fsum(abs(error) / len(event) for error in event) / tested_events
                   for event in errors.values())
        bias = fsum(fsum(error / len(event) for error in event) / tested_events
                    for event in errors.values())
        worst = max(abs(error) for event in errors.values() for error in event)
    out_of_range = len(rows) - len(tested_rows)
    min_row = min(tested_rows, default=None)
    max_row = max(tested_rows, default=None)
    failures = []
    if out_of_range:
        failures.append("VALIDATION_OUTSIDE_FIT_RANGE")
    if tested_events < limits.min_validation_events:
        failures.append("INSUFFICIENT_VALIDATION_EVENTS")
    if mae is not None and mae > limits.max_mae_m:
        failures.append("MAE_ABOVE_LIMIT")
    if worst is not None and worst > limits.max_abs_error_m:
        failures.append("MAX_ERROR_ABOVE_LIMIT")
    if min_row == max_row:
        failures.append("NO_VALIDATED_RANGE")

    return StageEvaluation(
        status="HOLD" if failures else "VALIDATED",
        total_pairs=len(rows), tested_pairs=len(tested_rows),
        validation_events=len({row.event_id for row in rows}), tested_events=tested_events,
        out_of_range_pairs=out_of_range,
        event_macro_mae_m=mae, event_macro_signed_bias_m=bias, max_abs_error_m=worst,
        min_validated_row_px=None if failures else min_row,
        max_validated_row_px=None if failures else max_row,
        failures=tuple(failures),
    )
