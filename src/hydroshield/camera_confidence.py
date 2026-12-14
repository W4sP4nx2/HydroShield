"""Contracts and event-level split conformal arithmetic for camera research."""

from collections import defaultdict
from fractions import Fraction
from math import ceil
from typing import Annotated, Literal, Sequence

from pydantic import BaseModel, ConfigDict, Field, model_validator

from hydroshield.camera_runtime import VisionRuntimeIdentity
from hydroshield.vision_capture import Identifier
from hydroshield.vision_metrics import Sha256

CameraLabel = Literal["non_water", "water"]
ConfidenceRole = Literal["calibration", "evaluation"]
EvidenceClass = Literal["synthetic_fixture", "target_site_confidence_study"]
UnitScore = Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]
Alpha = Annotated[float, Field(gt=0, lt=1, allow_inf_nan=False)]
PositiveCount = Annotated[int, Field(ge=1)]
LABELS: tuple[CameraLabel, CameraLabel] = ("non_water", "water")


class ConfidenceInput(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)


class ConfidencePlan(ConfidenceInput):
    schema_version: Literal[1]
    evidence_class: EvidenceClass
    authority_reference: Identifier
    model_sha256: Sha256
    vision_calibration_sha256: Sha256
    development_inventory_sha256: Sha256
    calibration_roster_sha256: Sha256
    evaluation_roster_sha256: Sha256
    evaluation_claim_directory: str = Field(min_length=1)
    alpha: Alpha
    jurisdiction: Identifier
    basin_id: Identifier
    station_id: Identifier
    camera_ids: tuple[Identifier, ...] = Field(min_length=1)
    cpu_threads: PositiveCount

    @model_validator(mode="after")
    def check_roles_and_scope(self):
        if self.calibration_roster_sha256 == self.evaluation_roster_sha256:
            raise ValueError("calibration and evaluation require separate rosters")
        if len(set(self.camera_ids)) != len(self.camera_ids):
            raise ValueError("approved camera IDs must be unique")
        return self


class ConfidenceFrame(ConfidenceInput):
    capture_record_id: Identifier
    label: CameraLabel
    label_adjudication_id: Identifier
    event_id: Identifier
    capture_sequence_id: Identifier
    duplicate_group_id: Identifier


class ConfidenceRoster(ConfidenceInput):
    schema_version: Literal[1]
    role: ConfidenceRole
    capture_index_sha256: Sha256
    frames: tuple[ConfidenceFrame, ...] = Field(min_length=1)


class ScoredFrame(ConfidenceFrame):
    camera_id: Identifier
    frame_sha256: Sha256
    native_rgb_sha256: Sha256
    serving_rgb_sha256: Sha256
    water_probability: UnitScore


class ThresholdFit(ConfidenceInput):
    alpha: Alpha
    events: PositiveCount
    rank: PositiveCount
    qhat: UnitScore
    events_by_label: dict[CameraLabel, int]
    status: Literal["FITTED", "HOLD_INSUFFICIENT_EVENTS", "HOLD_VACUOUS_THRESHOLD"]


class ConfidenceFitReceipt(ConfidenceInput):
    schema_version: Literal[1]
    evidence_class: EvidenceClass
    plan_sha256: Sha256
    model_sha256: Sha256
    score_method: Literal["mean_top_pixel_decile"]
    method: Literal["event_max_split_conformal"]
    status: Literal["FITTED", "HOLD_INSUFFICIENT_EVENTS", "HOLD_VACUOUS_THRESHOLD"]
    measured_device: str
    runtime_identity: VisionRuntimeIdentity
    threshold: ThresholdFit
    frames: tuple[ScoredFrame, ...] = Field(min_length=1)


def _nonconformity(probability: float, label: CameraLabel) -> float:
    return 1.0 - probability if label == "water" else probability


def prediction_set(probability: float, qhat: float) -> tuple[CameraLabel, ...]:
    if not 0 <= probability <= 1 or not 0 <= qhat <= 1:
        raise ValueError("water scores and qhat must be finite and between zero and one")
    return tuple(label for label in LABELS if _nonconformity(probability, label) <= qhat)


def fit_event_threshold(frames: Sequence[ScoredFrame], alpha: float) -> ThresholdFit:
    """Use one maximum true-label score per calibration event."""
    if not frames or not 0 < alpha < 1:
        raise ValueError("threshold fitting requires scored frames and 0 < alpha < 1")
    event_scores: dict[str, float] = {}
    events_by_label: dict[CameraLabel, set[str]] = {label: set() for label in LABELS}
    for frame in frames:
        score = _nonconformity(frame.water_probability, frame.label)
        event_scores[frame.event_id] = max(score, event_scores.get(frame.event_id, 0.0))
        events_by_label[frame.label].add(frame.event_id)
    events = len(event_scores)
    rank = ceil((events + 1) * (1 - Fraction(str(alpha))))
    support = {label: len(groups) for label, groups in events_by_label.items()}
    if rank > events:
        return ThresholdFit(
            alpha=alpha, events=events, rank=rank, qhat=1.0, events_by_label=support,
            status="HOLD_INSUFFICIENT_EVENTS",
        )
    qhat = sorted(event_scores.values())[rank - 1]
    return ThresholdFit(
        alpha=alpha, events=events, rank=rank, qhat=qhat, events_by_label=support,
        status="HOLD_VACUOUS_THRESHOLD" if qhat == 1 else "FITTED",
    )


def _ratio(numerator: int, denominator: int) -> float | None:
    return numerator / denominator if denominator else None


def _coverage(rows: Sequence[tuple[ScoredFrame, tuple[CameraLabel, ...]]]) -> dict:
    events: dict[str, list[tuple[bool, bool]]] = defaultdict(list)
    covered_count = singleton_count = empty_count = wrong_singleton_count = 0
    for frame, labels in rows:
        covered = frame.label in labels
        singleton = len(labels) == 1
        covered_count += covered
        singleton_count += singleton
        empty_count += not labels
        wrong_singleton_count += singleton and not covered
        events[frame.event_id].append((covered, singleton))
    count = len(rows)
    event_count = len(events)
    events_covered = sum(all(covered for covered, _ in event) for event in events.values())
    events_accepted = sum(any(singleton for _, singleton in event) for event in events.values())
    events_wrong = sum(
        any(singleton and not covered for covered, singleton in event) for event in events.values()
    )
    return {
        "frames": {
            "count": count,
            "covered": covered_count,
            "singleton": singleton_count,
            "wrong_singleton": wrong_singleton_count,
            "empty": empty_count,
            "both": count - singleton_count - empty_count,
            "coverage": _ratio(covered_count, count),
            "singleton_rate": _ratio(singleton_count, count),
            "review_rate": _ratio(count - singleton_count, count),
            "accepted_error_rate": _ratio(wrong_singleton_count, singleton_count),
        },
        "events": {
            "count": event_count,
            "all_frames_covered": events_covered,
            "any_singleton": events_accepted,
            "any_wrong_singleton": events_wrong,
            "coverage": _ratio(events_covered, event_count),
            "accepted_error_rate": _ratio(events_wrong, events_accepted),
        },
    }


def evaluate_event_threshold(frames: Sequence[ScoredFrame], qhat: float) -> dict:
    """Count all-frame event coverage, useful singletons and human review load."""
    if not frames:
        raise ValueError("evaluation requires scored frames")
    rows = [(frame, prediction_set(frame.water_probability, qhat)) for frame in frames]
    by_camera: dict[str, list[tuple[ScoredFrame, tuple[CameraLabel, ...]]]] = defaultdict(list)
    by_label: dict[CameraLabel, list[tuple[ScoredFrame, tuple[CameraLabel, ...]]]] = defaultdict(list)
    for frame, labels in rows:
        by_camera[frame.camera_id].append((frame, labels))
        by_label[frame.label].append((frame, labels))
    return {
        **_coverage(rows),
        "by_camera": {camera: _coverage(items) for camera, items in sorted(by_camera.items())},
        "by_label": {label: _coverage(by_label[label]) for label in LABELS},
    }
