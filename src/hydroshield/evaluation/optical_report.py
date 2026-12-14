"""Recount the published ADR-019 test table without models or raw observations."""

from __future__ import annotations

import csv
import json
from hashlib import sha256
from pathlib import Path
from statistics import fmean

SCORES_SHA256 = "1b245830e7b74c601d333ca2918a7af9ee39e3b5d63692343ecac1f463de5f07"
METHODS = {
    "MNDWI": "MNDWI",
    "NDWI": "NDWI",
    "decoder": "Decoder only",
    "lora": "SegFormer-B0 with LoRA",
    "ADE20K": "Published ADE20K",
    "rgb": "RGB logistic regression",
}


def _checked(path: Path, expected: str) -> bytes:
    data = path.read_bytes()
    if sha256(data).hexdigest() != expected:
        raise ValueError(f"Changed study file {path.name}")
    return data


def recount(folder: Path) -> dict[str, dict[str, float]]:
    scores = json.loads(_checked(folder / "scores.json", SCORES_SHA256))
    plan = json.loads(_checked(folder / "test-plan.json", scores["test_plan_sha256"]))
    lock = json.loads(_checked(folder / "lock.json", plan["run_lock_sha256"]))
    for fit in ("lora.json", "decoder.json"):
        _checked(folder / fit, lock["artifacts"][fit])
    if plan["deployment_enabled"] is not False or scores["deployment_enabled"] is not False:
        raise ValueError("Only the research comparison is supported")
    ids = set(plan["test_ids"])
    if len(ids) != 67 or set(plan["methods"]) != METHODS.keys():
        raise ValueError("Unexpected test roster")
    raw = _checked(folder / "chips.csv", scores["per_chip_sha256"])
    records = list(csv.DictReader(raw.decode().splitlines()))
    rows = {(row["id"], row["method"]): row for row in records}
    if len(rows) != len(records) or rows.keys() != {(i, m) for i in ids for m in METHODS}:
        raise ValueError("Missing, duplicate or unexpected chip and method pairs")
    for chip in ids:
        supports = set()
        for method in METHODS:
            row = rows[chip, method]
            tp, fn, fp, tn = (
                int(row[k])
                for k in ("true_positive", "false_negative", "false_positive", "true_negative")
            )
            if tp + fn + fp + tn != int(row["valid_pixels"]):
                raise ValueError("Invalid confusion matrix")
            supports.add((tp + fn, tn + fp))
        if len(supports) != 1:
            raise ValueError("Reference support differs across methods")

    result = {}
    for method in METHODS:
        subset = [rows[i, method] for i in sorted(ids)]
        saved = scores["methods"][method]
        counts = {}
        for field in (
            "true_positive",
            "false_negative",
            "false_positive",
            "true_negative",
            "valid_pixels",
        ):
            counts[field] = sum(int(row[field]) for row in subset)
            if counts[field] != saved[field]:
                raise ValueError(f"Invalid pooled {field} for {method}")
        tp, fn, fp = (counts[key] for key in ("true_positive", "false_negative", "false_positive"))
        metrics = {
            "water_iou": tp / (tp + fn + fp),
            "mean_boundary_f1": fmean(float(row["boundary_f1"]) for row in subset),
            "water_precision": tp / (tp + fp),
            "water_recall": tp / (tp + fn),
        }
        if any(abs(saved[k] - value) > 1e-12 for k, value in metrics.items()):
            raise ValueError(f"Score mismatch for {method}")
        result[method] = metrics
    return result


def table(folder: Path) -> str:
    results = recount(folder)
    lines = [
        "| Method | Water IoU | Mean boundary F1 | Water precision | Water recall |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for method, name in METHODS.items():
        values = " | ".join(f"{v:.2%}" for v in results[method].values())
        lines.append(f"| {name} | {values} |")
    return "\n".join(lines)


if __name__ == "__main__":
    print(table(Path("tests/fixtures/optical")))
