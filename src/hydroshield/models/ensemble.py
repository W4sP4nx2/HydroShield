from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping, Sequence

import numpy as np


def softmax(scores: np.ndarray, temperature: float = 1.0) -> np.ndarray:
    values = np.asarray(scores, dtype=np.float64)
    if values.ndim != 2:
        raise ValueError("scores must have shape [samples, classes]")
    if temperature <= 0:
        raise ValueError("temperature must be positive")
    scaled = values / temperature
    scaled -= scaled.max(axis=1, keepdims=True)
    exponent = np.exp(scaled)
    return (exponent / exponent.sum(axis=1, keepdims=True)).astype(np.float32)


def fit_temperature(
    scores: np.ndarray,
    targets: np.ndarray,
    candidates: np.ndarray | None = None,
) -> float:
    """Fit one validation temperature by deterministic NLL grid search."""
    scores = np.asarray(scores, dtype=np.float64)
    targets = np.asarray(targets, dtype=np.int64)
    if scores.ndim != 2 or len(scores) != len(targets):
        raise ValueError("scores and targets must have matching sample counts")
    if len(targets) == 0:
        raise ValueError("temperature fitting requires validation samples")
    if targets.min() < 0 or targets.max() >= scores.shape[1]:
        raise ValueError("target index is outside the score columns")
    grid = (
        np.logspace(-2, 1.5, 160, dtype=np.float64)
        if candidates is None
        else np.asarray(candidates, dtype=np.float64)
    )
    if grid.ndim != 1 or len(grid) == 0 or np.any(grid <= 0):
        raise ValueError("temperature candidates must be a non-empty positive vector")

    losses = []
    rows = np.arange(len(targets))
    for value in grid:
        probabilities = softmax(scores, temperature=float(value))
        chosen = np.maximum(probabilities[rows, targets], 1e-12)
        losses.append(float(-np.log(chosen).mean()))
    return float(grid[int(np.argmin(losses))])


def weighted_soft_vote(
    probabilities_by_model: Mapping[str, np.ndarray],
    weights: Mapping[str, float] | None = None,
) -> np.ndarray:
    if not probabilities_by_model:
        raise ValueError("at least one model probability matrix is required")
    names = list(probabilities_by_model)
    matrices = [np.asarray(probabilities_by_model[name], dtype=np.float64) for name in names]
    shape = matrices[0].shape
    if len(shape) != 2 or any(matrix.shape != shape for matrix in matrices):
        raise ValueError("all probability matrices must share [samples, classes] shape")
    if any(np.any(matrix < 0) for matrix in matrices):
        raise ValueError("probabilities cannot be negative")

    normalized = []
    for matrix in matrices:
        totals = matrix.sum(axis=1, keepdims=True)
        if np.any(totals <= 0):
            raise ValueError("each probability row must have positive mass")
        normalized.append(matrix / totals)

    if weights is None:
        weight_values = np.ones(len(names), dtype=np.float64)
    else:
        unknown = set(weights) - set(names)
        if unknown:
            raise ValueError(f"weights contain unknown models: {sorted(unknown)}")
        weight_values = np.asarray([weights.get(name, 0.0) for name in names], dtype=np.float64)
    if np.any(weight_values < 0) or weight_values.sum() <= 0:
        raise ValueError("model weights must be non-negative with positive total")
    weight_values /= weight_values.sum()

    fused = sum(weight * matrix for weight, matrix in zip(weight_values, normalized))
    return fused.astype(np.float32)


@dataclass(frozen=True)
class EnsembleDecision:
    label: str
    confidence: float
    margin: float
    votes: int
    accepted: bool
    reason: str


def make_decisions(
    probabilities_by_model: Mapping[str, np.ndarray],
    classes: Sequence[str],
    *,
    weights: Mapping[str, float] | None = None,
    min_votes: int = 3,
    min_confidence: float = 0.70,
    min_margin: float = 0.15,
    reject_label: str = "needs_review",
) -> list[EnsembleDecision]:
    if min_votes < 1 or min_votes > len(probabilities_by_model):
        raise ValueError("min_votes must be between 1 and the number of models")
    fused = weighted_soft_vote(probabilities_by_model, weights=weights)
    if len(classes) != fused.shape[1] or len(classes) < 2:
        raise ValueError("classes must match at least two probability columns")

    per_model_predictions = np.stack(
        [np.argmax(values, axis=1) for values in probabilities_by_model.values()], axis=0
    )
    output: list[EnsembleDecision] = []
    for row_index, row in enumerate(fused):
        winner = int(np.argmax(row))
        ordered = np.sort(row)
        confidence = float(row[winner])
        margin = float(ordered[-1] - ordered[-2])
        votes = int(np.count_nonzero(per_model_predictions[:, row_index] == winner))

        failures = []
        if votes < min_votes:
            failures.append("votes")
        if confidence < min_confidence:
            failures.append("confidence")
        if margin < min_margin:
            failures.append("margin")
        accepted = not failures
        output.append(
            EnsembleDecision(
                label=str(classes[winner]) if accepted else reject_label,
                confidence=confidence,
                margin=margin,
                votes=votes,
                accepted=accepted,
                reason="accepted" if accepted else "review:" + ",".join(failures),
            )
        )
    return output
