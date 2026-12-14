from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import numpy as np
import pandas as pd
from sklearn.base import ClassifierMixin
from sklearn.compose import ColumnTransformer
from sklearn.dummy import DummyClassifier
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    average_precision_score,
    balanced_accuracy_score,
    brier_score_loss,
    confusion_matrix,
    f1_score,
    roc_auc_score,
)
from sklearn.model_selection import StratifiedKFold, cross_val_predict
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

POTABILITY_SOURCE_COLUMNS = {
    "ph": "ph",
    "Hardness": "hardness",
    "Solids": "total_dissolved_solids",
    "Chloramines": "chloramines",
    "Sulfate": "sulfate",
    "Conductivity": "conductivity",
    "Organic_carbon": "total_organic_carbon",
    "Trihalomethanes": "trihalomethanes",
    "Turbidity": "turbidity",
}
FEATURE_COLUMNS = tuple(POTABILITY_SOURCE_COLUMNS.values())
TARGET_COLUMN = "potable_proxy"


def _require_columns(frame: pd.DataFrame, columns: Sequence[str]) -> None:
    missing = sorted(set(columns) - set(frame.columns))
    if missing:
        raise ValueError(f"missing required columns: {missing}")


def canonicalize_potability_frame(
    frame: pd.DataFrame,
    *,
    source_revision: str = "kaggle-v3",
    folds: int = 5,
    seed: int = 42,
) -> pd.DataFrame:
    """Create a deterministic exploratory table without inventing site metadata."""
    _require_columns(frame, [*POTABILITY_SOURCE_COLUMNS, "Potability"])
    if folds < 2:
        raise ValueError("folds must be at least 2")

    output = pd.DataFrame(index=frame.index)
    output["sample_id"] = [
        f"water-potability-v3-{index:05d}" for index in range(len(frame))
    ]
    output["source_dataset"] = "adityakadiwal/water-potability"
    output["source_revision"] = source_revision
    for source, canonical in POTABILITY_SOURCE_COLUMNS.items():
        output[canonical] = pd.to_numeric(frame[source], errors="coerce")

    target = pd.to_numeric(frame["Potability"], errors="raise").astype("int8")
    if not set(target.unique()).issubset({0, 1}):
        raise ValueError("Potability must contain only binary labels 0 and 1")
    output[TARGET_COLUMN] = target.to_numpy()

    splitter = StratifiedKFold(n_splits=folds, shuffle=True, random_state=seed)
    output["exploratory_fold"] = -1
    placeholder = np.zeros(len(output), dtype=np.uint8)
    for fold, (_, test_indices) in enumerate(splitter.split(placeholder, target)):
        output.iloc[test_indices, output.columns.get_loc("exploratory_fold")] = fold
    output["exploratory_fold"] = output["exploratory_fold"].astype("int8")
    return output.reset_index(drop=True)


def profile_table(frame: pd.DataFrame) -> dict[str, Any]:
    """Return JSON-safe structural data-quality metrics without exposing rows."""
    missing = frame.isna().sum()
    return {
        "rows": len(frame),
        "columns": len(frame.columns),
        "column_names": [str(column) for column in frame.columns],
        "duplicate_rows": int(frame.duplicated().sum()),
        "missing_cells": int(missing.sum()),
        "missing_by_column": {
            str(column): int(count)
            for column, count in missing.items()
            if int(count) > 0
        },
    }


def expected_calibration_error(
    y_true: Sequence[int] | np.ndarray,
    probabilities: Sequence[float] | np.ndarray,
    *,
    bins: int = 10,
) -> float:
    """Compute equal-width expected calibration error for binary predictions."""
    labels = np.asarray(y_true, dtype=np.int8)
    scores = np.asarray(probabilities, dtype=np.float64)
    if labels.shape != scores.shape or labels.ndim != 1:
        raise ValueError("labels and probabilities must be matching 1-D arrays")
    if bins < 2 or np.any((scores < 0.0) | (scores > 1.0)):
        raise ValueError("probabilities must be in [0, 1] and bins must be >= 2")

    edges = np.linspace(0.0, 1.0, bins + 1)
    assignments = np.minimum(np.digitize(scores, edges[1:-1]), bins - 1)
    error = 0.0
    for index in range(bins):
        selected = assignments == index
        if not np.any(selected):
            continue
        weight = float(np.mean(selected))
        confidence = float(np.mean(scores[selected]))
        observed_rate = float(np.mean(labels[selected]))
        error += weight * abs(confidence - observed_rate)
    return float(error)


def binary_probability_metrics(
    y_true: Sequence[int] | np.ndarray,
    probabilities: Sequence[float] | np.ndarray,
    *,
    threshold: float = 0.5,
) -> dict[str, float | int]:
    labels = np.asarray(y_true, dtype=np.int8)
    scores = np.asarray(probabilities, dtype=np.float64)
    predictions = (scores >= threshold).astype(np.int8)
    tn, fp, fn, tp = confusion_matrix(labels, predictions, labels=[0, 1]).ravel()
    sensitivity = tp / (tp + fn) if tp + fn else 0.0
    specificity = tn / (tn + fp) if tn + fp else 0.0
    return {
        "rows": int(labels.size),
        "positive_prevalence": float(np.mean(labels)),
        "average_precision": float(average_precision_score(labels, scores)),
        "roc_auc": float(roc_auc_score(labels, scores)),
        "balanced_accuracy": float(balanced_accuracy_score(labels, predictions)),
        "sensitivity": float(sensitivity),
        "specificity": float(specificity),
        "f1": float(f1_score(labels, predictions, zero_division=0)),
        "brier_score": float(brier_score_loss(labels, scores)),
        "expected_calibration_error": expected_calibration_error(labels, scores),
    }


def _baseline_models() -> dict[str, ClassifierMixin]:
    logistic_preprocessor = ColumnTransformer(
        [
            (
                "numeric",
                Pipeline(
                    [
                        ("imputer", SimpleImputer(strategy="median")),
                        ("scale", StandardScaler()),
                    ]
                ),
                list(FEATURE_COLUMNS),
            )
        ],
        remainder="drop",
    )
    tree_preprocessor = ColumnTransformer(
        [("numeric", SimpleImputer(strategy="median"), list(FEATURE_COLUMNS))],
        remainder="drop",
    )
    return {
        "prevalence_dummy": Pipeline(
            [
                ("imputer", SimpleImputer(strategy="median")),
                ("model", DummyClassifier(strategy="prior")),
            ]
        ),
        "logistic_regression": Pipeline(
            [
                ("prepare", logistic_preprocessor),
                (
                    "model",
                    LogisticRegression(
                        class_weight="balanced",
                        max_iter=2_000,
                        random_state=42,
                    ),
                ),
            ]
        ),
        "hist_gradient_boosting": Pipeline(
            [
                ("prepare", tree_preprocessor),
                (
                    "model",
                    HistGradientBoostingClassifier(
                        learning_rate=0.05,
                        max_iter=200,
                        max_leaf_nodes=15,
                        l2_regularization=1.0,
                        random_state=42,
                    ),
                ),
            ]
        ),
    }


def evaluate_exploratory_baselines(frame: pd.DataFrame) -> pd.DataFrame:
    """Evaluate deterministic out-of-fold baselines on declared exploratory folds."""
    _require_columns(frame, [*FEATURE_COLUMNS, TARGET_COLUMN, "exploratory_fold"])
    labels = frame[TARGET_COLUMN].to_numpy(dtype=np.int8)
    features = frame.loc[:, FEATURE_COLUMNS]
    folds = frame["exploratory_fold"].to_numpy(dtype=np.int8)
    split_indices = [
        (np.flatnonzero(folds != fold), np.flatnonzero(folds == fold))
        for fold in sorted(np.unique(folds))
    ]

    results = []
    for name, model in _baseline_models().items():
        probabilities = cross_val_predict(
            model,
            features,
            labels,
            cv=split_indices,
            method="predict_proba",
            n_jobs=1,
        )[:, 1]
        metrics = binary_probability_metrics(labels, probabilities)
        results.append({"model": name, **metrics})
    return (
        pd.DataFrame(results)
        .sort_values("average_precision", ascending=False)
        .reset_index(drop=True)
    )
