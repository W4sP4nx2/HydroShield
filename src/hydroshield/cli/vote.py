from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from pathlib import Path

import numpy as np
from sklearn.metrics import accuracy_score, balanced_accuracy_score, f1_score

from hydroshield.models.ensemble import (
    fit_temperature,
    make_decisions,
    softmax,
    weighted_soft_vote,
)
from hydroshield.models.prototypes import PrototypeModel, sample_support_indices


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Calibrate and soft-vote multiple prototype classifiers"
    )
    parser.add_argument("--embeddings", type=Path, nargs="+", required=True)
    parser.add_argument("--shots", type=int, default=8)
    parser.add_argument("--seed", type=int, default=11)
    parser.add_argument("--metric", choices=["cosine", "euclidean"], default="cosine")
    parser.add_argument("--weighting", choices=["equal", "validation_f1"], default="equal")
    parser.add_argument("--min-votes", type=int, default=3)
    parser.add_argument("--min-confidence", type=float, default=0.70)
    parser.add_argument("--min-margin", type=float, default=0.15)
    parser.add_argument("--reject-label", default="needs_review")
    parser.add_argument("--output", type=Path, required=True)
    return parser.parse_args()


def load_archive(path: Path) -> dict[str, np.ndarray | str]:
    with np.load(path, allow_pickle=False) as archive:
        required = {"embeddings", "label", "split", "image_path"}
        missing = required - set(archive.files)
        if missing:
            raise ValueError(f"{path} is missing archive fields: {sorted(missing)}")
        return {
            "embeddings": archive["embeddings"].astype(np.float32),
            "label": archive["label"].astype(str),
            "split": archive["split"].astype(str),
            "image_path": archive["image_path"].astype(str),
            "model": (
                str(archive["model"].item()) if "model" in archive.files else path.stem
            ),
        }


def validate_alignment(archives: list[dict[str, np.ndarray | str]]) -> None:
    reference = archives[0]
    for index, archive in enumerate(archives[1:], start=2):
        for field in ("label", "split", "image_path"):
            if not np.array_equal(archive[field], reference[field]):
                raise ValueError(
                    f"embedding archive {index} has different {field} rows; "
                    "all encoders must use the identical manifest order"
                )


def encode_targets(labels: np.ndarray, classes: np.ndarray) -> np.ndarray:
    lookup = {label: index for index, label in enumerate(classes.tolist())}
    try:
        return np.asarray([lookup[label] for label in labels.tolist()], dtype=np.int64)
    except KeyError as exc:
        raise ValueError(f"evaluation label {exc.args[0]!r} was absent from support") from exc


def metrics(truth: np.ndarray, prediction: np.ndarray) -> dict[str, float]:
    return {
        "accuracy": float(accuracy_score(truth, prediction)),
        "balanced_accuracy": float(balanced_accuracy_score(truth, prediction)),
        "macro_f1": float(f1_score(truth, prediction, average="macro", zero_division=0)),
    }


def unique_model_name(raw_name: str, used: set[str]) -> str:
    name = raw_name
    counter = 2
    while name in used:
        name = f"{raw_name}#{counter}"
        counter += 1
    used.add(name)
    return name


def main() -> None:
    args = parse_args()
    if len(args.embeddings) < 2:
        raise ValueError("voting requires at least two embedding archives")
    archives = [load_archive(path) for path in args.embeddings]
    validate_alignment(archives)

    reference = archives[0]
    labels = np.asarray(reference["label"])
    splits = np.asarray(reference["split"])
    image_paths = np.asarray(reference["image_path"])
    train_mask = splits == "train"
    validation_mask = splits == "val"
    test_mask = splits == "test"
    if not train_mask.any() or not validation_mask.any() or not test_mask.any():
        raise ValueError("voting requires non-empty train, val, and test splits")

    train_labels = labels[train_mask]
    support_indices = sample_support_indices(
        train_labels, shots=args.shots, seed=args.seed
    )
    classes = np.unique(train_labels)
    validation_targets = encode_targets(labels[validation_mask], classes)

    validation_probabilities: dict[str, np.ndarray] = {}
    test_probabilities: dict[str, np.ndarray] = {}
    temperatures: dict[str, float] = {}
    per_model: dict[str, dict[str, object]] = {}
    used_names: set[str] = set()

    for archive in archives:
        name = unique_model_name(str(archive["model"]), used_names)
        embeddings = np.asarray(archive["embeddings"])
        classifier = PrototypeModel.fit(
            embeddings[train_mask][support_indices], train_labels[support_indices]
        )
        if not np.array_equal(classifier.classes, classes):
            raise RuntimeError(f"class order mismatch for model {name}")

        validation_scores = classifier.score(
            embeddings[validation_mask], metric=args.metric
        )
        temperature = fit_temperature(validation_scores, validation_targets)
        validation_probability = softmax(validation_scores, temperature=temperature)
        test_probability = softmax(
            classifier.score(embeddings[test_mask], metric=args.metric),
            temperature=temperature,
        )
        validation_prediction = classes[np.argmax(validation_probability, axis=1)]
        test_prediction = classes[np.argmax(test_probability, axis=1)]

        temperatures[name] = temperature
        validation_probabilities[name] = validation_probability
        test_probabilities[name] = test_probability
        per_model[name] = {
            "validation": metrics(labels[validation_mask], validation_prediction),
            "test": metrics(labels[test_mask], test_prediction),
        }

    if args.weighting == "validation_f1":
        raw_weights = {
            name: max(float(report["validation"]["macro_f1"]), 1e-6)
            for name, report in per_model.items()
        }
    else:
        raw_weights = {name: 1.0 for name in test_probabilities}
    total_weight = sum(raw_weights.values())
    weights = {name: value / total_weight for name, value in raw_weights.items()}

    fused = weighted_soft_vote(test_probabilities, weights=weights)
    forced_prediction = classes[np.argmax(fused, axis=1)]
    decisions = make_decisions(
        test_probabilities,
        classes=classes.tolist(),
        weights=weights,
        min_votes=args.min_votes,
        min_confidence=args.min_confidence,
        min_margin=args.min_margin,
        reject_label=args.reject_label,
    )
    accepted = np.asarray([decision.accepted for decision in decisions], dtype=bool)
    accepted_prediction = np.asarray([decision.label for decision in decisions], dtype=str)
    selective_metrics = (
        metrics(labels[test_mask][accepted], accepted_prediction[accepted])
        if accepted.any()
        else None
    )

    payload = {
        "config": {
            "shots": args.shots,
            "seed": args.seed,
            "metric": args.metric,
            "weighting": args.weighting,
            "min_votes": args.min_votes,
            "min_confidence": args.min_confidence,
            "min_margin": args.min_margin,
            "reject_label": args.reject_label,
        },
        "classes": classes.tolist(),
        "temperatures": temperatures,
        "weights": weights,
        "per_model": per_model,
        "ensemble": {
            "forced": metrics(labels[test_mask], forced_prediction),
            "accepted": selective_metrics,
            "coverage": float(accepted.mean()),
        },
        "predictions": [
            {
                "image_path": str(path),
                "truth": str(truth),
                "forced_label": str(forced),
                **asdict(decision),
            }
            for path, truth, forced, decision in zip(
                image_paths[test_mask], labels[test_mask], forced_prediction, decisions
            )
        ],
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(payload["ensemble"], indent=2))
    print(f"Saved voting report to {args.output}")


if __name__ == "__main__":
    main()
