from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

import numpy as np

Metric = Literal["cosine", "euclidean"]


def l2_normalize(values: np.ndarray, eps: float = 1e-12) -> np.ndarray:
    values = np.asarray(values, dtype=np.float32)
    if values.ndim != 2:
        raise ValueError(f"expected a 2-D array, received shape {values.shape}")
    norms = np.linalg.norm(values, axis=1, keepdims=True)
    return values / np.maximum(norms, eps)


@dataclass(frozen=True)
class PrototypeModel:
    classes: np.ndarray
    prototypes: np.ndarray

    @classmethod
    def fit(cls, embeddings: np.ndarray, labels: np.ndarray) -> "PrototypeModel":
        embeddings = np.asarray(embeddings, dtype=np.float32)
        labels = np.asarray(labels).astype(str)
        if embeddings.ndim != 2 or len(embeddings) != len(labels):
            raise ValueError("embeddings must be [samples, features] and match labels")
        if len(labels) == 0:
            raise ValueError("cannot fit prototypes without support samples")

        normalized = l2_normalize(embeddings)
        classes = np.unique(labels)
        prototypes = np.stack([normalized[labels == label].mean(axis=0) for label in classes])
        return cls(classes=classes, prototypes=l2_normalize(prototypes))

    def score(self, embeddings: np.ndarray, metric: Metric = "cosine") -> np.ndarray:
        queries = l2_normalize(embeddings)
        if metric == "cosine":
            return queries @ self.prototypes.T
        if metric == "euclidean":
            deltas = queries[:, None, :] - self.prototypes[None, :, :]
            return -np.linalg.norm(deltas, axis=2)
        raise ValueError(f"unsupported metric: {metric}")

    def predict(self, embeddings: np.ndarray, metric: Metric = "cosine") -> np.ndarray:
        scores = self.score(embeddings, metric=metric)
        return self.classes[np.argmax(scores, axis=1)]


def sample_support_indices(labels: np.ndarray, shots: int, seed: int) -> np.ndarray:
    """Choose exactly ``shots`` examples per class without replacement."""
    if shots < 1:
        raise ValueError("shots must be at least 1")
    labels = np.asarray(labels).astype(str)
    rng = np.random.default_rng(seed)
    selected: list[int] = []
    for label in np.unique(labels):
        candidates = np.flatnonzero(labels == label)
        if len(candidates) < shots:
            raise ValueError(
                f"class {label!r} has {len(candidates)} support samples, fewer than {shots}"
            )
        selected.extend(rng.choice(candidates, size=shots, replace=False).tolist())
    return np.asarray(sorted(selected), dtype=np.int64)
