"""Paired boundary summaries for the verified alpine camera reference."""

from collections import defaultdict
from dataclasses import dataclass
from statistics import fmean, median

import numpy as np

from .metrics import boundary_metrics, has_target_boundary
from .photi_lakeice_baselines import FrameKey, IGNORE


@dataclass(frozen=True)
class FrameBoundary:
    supported: bool
    has_valid_pixels: bool
    has_water: bool
    by_rule: dict[str, tuple[float | None, bool]]
    graph_mask_disagreements: tuple[int, int] | None


class PhotiBoundaryMetrics:
    """Score reference-supported interfaces on the native pixel grid."""

    def __init__(self, tolerance: int = 3):
        if type(tolerance) is not int or tolerance < 0:
            raise ValueError("native boundary tolerance must be a nonnegative integer")
        self.tolerance = tolerance
        self._frames: dict[FrameKey, FrameBoundary] = {}
        self._rule_names: tuple[str, ...] = ()

    def add(self, key: FrameKey, truth: np.ndarray, predictions: dict[str, np.ndarray]) -> None:
        if key in self._frames:
            raise ValueError("duplicate native boundary frame")
        if not predictions or (self._rule_names and set(predictions) != set(self._rule_names)):
            raise ValueError("each frame requires the same prediction rules")
        if truth.ndim != 2 or any(mask.shape != truth.shape for mask in predictions.values()):
            raise ValueError("boundary truth and predictions must match the native grid")

        valid = truth != IGNORE
        has_valid_pixels = bool(valid.any())
        has_water = bool((truth == 1).any())
        supported = has_target_boundary(truth, ignore_value=IGNORE)
        seen = {}
        for name, prediction in predictions.items():
            if supported:
                result = boundary_metrics(truth, prediction, tolerance=self.tolerance, ignore_value=IGNORE)
                seen[name] = (result["boundary_f1"], result["predicted_boundary_pixels"] > 0)
            else:
                predicted = has_target_boundary(np.where(valid, prediction, IGNORE), ignore_value=IGNORE)
                seen[name] = (None, predicted)
        graph_mask_disagreements = None
        if predictions.keys() >= {"fp32", "fp16_weights"}:
            changed = int(np.count_nonzero((predictions["fp32"] != predictions["fp16_weights"]) & valid))
            graph_mask_disagreements = changed, int(np.count_nonzero(valid))
        self._frames[key] = FrameBoundary(
            supported, has_valid_pixels, has_water, seen, graph_mask_disagreements
        )
        if not self._rule_names:
            self._rule_names = tuple(predictions)

    def _summarize(self, frames: list[FrameBoundary]) -> dict:
        supported = [frame for frame in frames if frame.supported]
        without_reference = [frame for frame in frames if frame.has_valid_pixels and not frame.supported]
        rules = {}
        for name in self._rule_names:
            scores = [frame.by_rule[name][0] for frame in supported]
            rules[name] = {
                "mean_boundary_f1": fmean(scores) if scores else None,
                "median_boundary_f1": median(scores) if scores else None,
                "zero_boundary_f1_frames": scores.count(0.0),
                "missing_predicted_boundary_frames": sum(not frame.by_rule[name][1] for frame in supported),
                "predicted_boundary_without_reference_frames": sum(
                    frame.by_rule[name][1] for frame in without_reference
                ),
            }
        output = {
            "frames": len(frames),
            "reference_boundary_frames": len(supported),
            "scored_no_reference_frames": len(without_reference),
            "wet_without_reference_frames": sum(frame.has_water for frame in without_reference),
            "fully_ignored_frames": len(frames) - len(supported) - len(without_reference),
            "rules": rules,
        }
        disagreement = [
            frame.graph_mask_disagreements for frame in frames if frame.graph_mask_disagreements is not None
        ]
        if disagreement:
            diff_pixels = sum(changed for changed, _ in disagreement)
            total_pixels = sum(pixels for _, pixels in disagreement)
            output["onnx_mask_disagreement"] = {
                "different_scored_pixels": diff_pixels,
                "scored_pixels": total_pixels,
                "frames_with_differences": sum(changed > 0 for changed, _ in disagreement),
                "disagreement_fraction": diff_pixels / total_pixels if total_pixels else None,
                "max_frame_disagreement_fraction": max(
                    (changed / pixels for changed, pixels in disagreement if pixels), default=None
                ),
            }
        return output

    def summary(self) -> dict:
        groups: dict[tuple[str, str], list[FrameBoundary]] = defaultdict(list)
        for (camera, winter, _), frame in self._frames.items():
            groups[camera, winter].append(frame)
        return {
            "boundary_tolerance_native_px": self.tolerance,
            "pooled": self._summarize(list(self._frames.values())),
            "camera_winters": [
                {"camera": camera, "winter": winter, **self._summarize(frames)}
                for (camera, winter), frames in sorted(groups.items())
            ],
        }
