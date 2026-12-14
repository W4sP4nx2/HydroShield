from __future__ import annotations

import argparse
import json
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from hydroshield.evaluation.metrics import (
    boundary_metrics,
    calibration_error,
    confusion_counts,
    metrics_from_counts,
    segmentation_metrics,
    waterline_error,
)


def evaluate_sample(
    truth: np.ndarray,
    prediction: np.ndarray,
    *,
    water_probability: np.ndarray | None = None,
    boundary_tolerance: int = 3,
    calibration_bins: int = 10,
    ignore_value: int = 255,
) -> dict[str, Any]:
    result = segmentation_metrics(truth, prediction, ignore_value=ignore_value)
    result.update(
        boundary_metrics(
            truth,
            prediction,
            tolerance=boundary_tolerance,
            ignore_value=ignore_value,
        )
    )
    result.update(waterline_error(truth, prediction, ignore_value=ignore_value))
    if water_probability is not None:
        result.update(
            calibration_error(
                truth,
                water_probability,
                bins=calibration_bins,
                ignore_value=ignore_value,
            )
        )
    return result


def target_boundary_summary(samples: Sequence[dict[str, Any]]) -> dict[str, Any]:
    """Score a prediction on the reference masks with a visible boundary."""
    supported_ids = []
    scores = []
    scored_without_target = 0
    predicted_without_target = 0
    for row in samples:
        if row["target_boundary_pixels"] > 0:
            score = row["boundary_f1"]
            if score is None or not 0 <= score <= 1:
                raise ValueError("a reference-supported sample requires a valid Boundary F1 score")
            supported_ids.append(row["sample_id"])
            scores.append(score)
        elif row["valid_pixels"] > 0:
            scored_without_target += 1
            predicted_without_target += int(row["predicted_boundary_pixels"] > 0)
    return {
        "mean_boundary_f1": float(np.mean(scores)) if scores else None,
        "sample_ids": supported_ids,
        "scored_without_target_samples": scored_without_target,
        "predicted_without_target_samples": predicted_without_target,
    }


@dataclass
class EvaluationAccumulator:
    boundary_tolerance: int = 3
    ignore_value: int = 255
    samples: list[dict[str, Any]] = field(default_factory=list)
    _counts: dict[str, int] = field(
        default_factory=lambda: {
            "true_positive": 0,
            "true_negative": 0,
            "false_positive": 0,
            "false_negative": 0,
            "valid_pixels": 0,
        }
    )

    def add(
        self,
        sample_id: str,
        truth: np.ndarray,
        prediction: np.ndarray,
        *,
        water_probability: np.ndarray | None = None,
        metadata: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        report = evaluate_sample(
            truth,
            prediction,
            water_probability=water_probability,
            boundary_tolerance=self.boundary_tolerance,
            ignore_value=self.ignore_value,
        )
        counts = confusion_counts(truth, prediction, ignore_value=self.ignore_value)
        for key in self._counts:
            self._counts[key] += counts[key]
        record = {"sample_id": sample_id, **(metadata or {}), **report}
        self.samples.append(record)
        return record

    def summary(self) -> dict[str, Any]:
        pooled = metrics_from_counts(self._counts)
        scalar_names = (
            "boundary_f1",
            "mean_absolute_waterline_error_px",
            "miss_rate",
            "expected_calibration_error",
            "brier_score",
        )
        macro: dict[str, float | None] = {}
        for name in scalar_names:
            values = [
                float(row[name])
                for row in self.samples
                if row.get(name) is not None and np.isfinite(float(row[name]))
            ]
            macro[f"mean_{name}"] = float(np.mean(values)) if values else None
            macro[f"{name}_defined_samples"] = len(values)
            macro[f"{name}_undefined_samples"] = len(self.samples) - len(values)
        scored_rows = [row for row in self.samples if row["valid_pixels"] > 0]
        dry_rows = [
            row for row in scored_rows
            if row["true_positive"] + row["false_negative"] == 0
        ]
        dry_false_positive_rows = [row for row in dry_rows if int(row["false_positive"]) > 0]
        return {
            "sample_count": len(self.samples),
            "boundary_tolerance_pixels": self.boundary_tolerance,
            "pooled": pooled,
            "macro": macro,
            "fully_ignored_sample_count": len(self.samples) - len(scored_rows),
            "dry_scene_count": len(dry_rows),
            "dry_scene_false_positive_rate": (
                len(dry_false_positive_rows) / len(dry_rows) if dry_rows else None
            ),
        }

    def to_dict(self) -> dict[str, Any]:
        return {"summary": self.summary(), "samples": self.samples}


def evaluate_archive(path: Path, *, boundary_tolerance: int = 3) -> dict[str, Any]:
    with np.load(path, allow_pickle=False) as archive:
        truth = archive["truth"]
        prediction = archive["prediction"]
        probability = archive["water_probability"] if "water_probability" in archive else None
        sample_ids = (
            archive["sample_id"].astype(str)
            if "sample_id" in archive
            else np.asarray([str(index) for index in range(len(truth))])
        )
    if truth.ndim != 3 or prediction.shape != truth.shape:
        raise ValueError("archive truth and prediction must have shape [samples, height, width]")
    if probability is not None and probability.shape != truth.shape:
        raise ValueError("water_probability must match truth shape")
    accumulator = EvaluationAccumulator(boundary_tolerance=boundary_tolerance)
    for index, sample_id in enumerate(sample_ids):
        accumulator.add(
            str(sample_id),
            truth[index],
            prediction[index],
            water_probability=None if probability is None else probability[index],
        )
    return accumulator.to_dict()


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate saved HydroShield mask arrays")
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--boundary-tolerance", type=int, default=3)
    args = parser.parse_args()
    report = evaluate_archive(args.archive, boundary_tolerance=args.boundary_tolerance)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report["summary"], indent=2))
    print(f"Wrote evaluation report to {args.output}")


if __name__ == "__main__":
    main()
