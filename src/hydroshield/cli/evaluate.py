from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
from sklearn.metrics import (
    accuracy_score,
    balanced_accuracy_score,
    confusion_matrix,
    f1_score,
    recall_score,
)

from hydroshield.models.prototypes import PrototypeModel, sample_support_indices


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Evaluate few-shot class prototypes")
    parser.add_argument("--embeddings", type=Path, required=True)
    parser.add_argument("--metric", choices=["cosine", "euclidean"], default="cosine")
    parser.add_argument("--shots", type=int, nargs="+", default=[1, 2, 4, 8])
    parser.add_argument("--seeds", type=int, nargs="+", default=[11, 22, 33, 44, 55])
    parser.add_argument("--evaluation-split", choices=["val", "test"], default="val")
    parser.add_argument("--output", type=Path, required=True)
    return parser.parse_args()


def metric_record(truth: np.ndarray, prediction: np.ndarray) -> dict[str, object]:
    classes = np.unique(np.concatenate([truth, prediction]))
    recalls = recall_score(
        truth, prediction, labels=classes, average=None, zero_division=0
    )
    return {
        "accuracy": float(accuracy_score(truth, prediction)),
        "balanced_accuracy": float(balanced_accuracy_score(truth, prediction)),
        "macro_f1": float(f1_score(truth, prediction, average="macro", zero_division=0)),
        "per_class_recall": {
            label: float(value) for label, value in zip(classes.tolist(), recalls.tolist())
        },
        "confusion_matrix": confusion_matrix(
            truth, prediction, labels=classes
        ).tolist(),
        "confusion_matrix_labels": classes.tolist(),
    }


def main() -> None:
    args = parse_args()
    with np.load(args.embeddings, allow_pickle=False) as archive:
        embeddings = archive["embeddings"].astype(np.float32)
        labels = archive["label"].astype(str)
        splits = archive["split"].astype(str)
        model_name = str(archive["model"].item()) if "model" in archive else "unknown"

    train_mask = splits == "train"
    evaluation_mask = splits == args.evaluation_split
    if not train_mask.any() or not evaluation_mask.any():
        raise ValueError("archive must contain train and requested evaluation rows")
    train_embeddings, train_labels = embeddings[train_mask], labels[train_mask]
    eval_embeddings, eval_labels = embeddings[evaluation_mask], labels[evaluation_mask]

    results: list[dict[str, object]] = []
    for shots in args.shots:
        for seed in args.seeds:
            indices = sample_support_indices(train_labels, shots=shots, seed=seed)
            classifier = PrototypeModel.fit(train_embeddings[indices], train_labels[indices])
            prediction = classifier.predict(eval_embeddings, metric=args.metric)
            record: dict[str, object] = {"shots": shots, "seed": seed}
            record.update(metric_record(eval_labels, prediction))
            results.append(record)

    summary: dict[str, dict[str, float]] = {}
    for shots in args.shots:
        subset = [row for row in results if row["shots"] == shots]
        summary[str(shots)] = {}
        for name in ("accuracy", "balanced_accuracy", "macro_f1"):
            values = np.asarray([float(row[name]) for row in subset], dtype=np.float64)
            summary[str(shots)][f"{name}_mean"] = float(values.mean())
            summary[str(shots)][f"{name}_std"] = float(values.std(ddof=0))

    payload = {
        "model": model_name,
        "metric": args.metric,
        "evaluation_split": args.evaluation_split,
        "runs": results,
        "summary": summary,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))
    print(f"Saved report to {args.output}")


if __name__ == "__main__":
    main()
