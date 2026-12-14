"""Verify the frozen field models and replay archived observations with ONNX Runtime."""

from __future__ import annotations

import argparse
from datetime import datetime, timedelta
from hashlib import sha256
from pathlib import Path

import numpy as np
import onnxruntime as ort
from sklearn.metrics import average_precision_score

from hydroshield.cli.replay_intake import write_receipt
from hydroshield.evaluation.buoy_windows import HORIZONS, buoy_windows
from hydroshield.evaluation.public_water_replay import field_cohorts, verified_manifest
from hydroshield.public_indicator_receipt import read_public_indicators


def independent_origins(windows: dict) -> list[str]:
    """Greedy selection of common origins with disjoint history and target slots."""
    common = set.intersection(*({r["id"] for r in task["forward"]} for task in windows.values()))
    selected = []
    previous_end = None
    for identifier in sorted(common):
        stamp = datetime.fromisoformat(identifier)
        if previous_end is None or stamp - timedelta(hours=2) > previous_end:
            selected.append(identifier)
            previous_end = stamp + timedelta(minutes=max(HORIZONS))
    return selected


def load_model(run: Path, prefix: str, model: dict) -> ort.InferenceSession:
    for role in ("base", "adapter"):
        weights = (run / f"{prefix}-{role}.safetensors").read_bytes()
        if sha256(weights).hexdigest() != model[role]["sha256"]:
            raise ValueError(f"{prefix} {role} weights differ from the research study")
    graph = (run / f"{prefix}-field.onnx").read_bytes()
    if sha256(graph).hexdigest() != model["onnx"]["sha256"]:
        raise ValueError(f"{prefix} ONNX digest mismatch")
    options = ort.SessionOptions()
    options.intra_op_num_threads = 1
    return ort.InferenceSession(graph, options, providers=["CPUExecutionProvider"])


def score(session: ort.InferenceSession, values: list[float]) -> float:
    fields = np.asarray([values], dtype=np.float32)
    if fields.shape != (1, 3) or not np.isfinite(fields).all():
        raise ValueError("Expected three finite model inputs")
    result = float(session.run(["score"], {"fields": fields})[0].item())
    if not 0 <= result <= 1:
        raise ValueError("Invalid ONNX score")
    return result


def _verify_scores(scores: np.ndarray, labels: np.ndarray, model: dict) -> dict:
    actual = float(average_precision_score(labels, scores))
    selected = scores >= .5
    expected = model["metrics"]["lora"]
    if (
        len(labels) != model["onnx"]["samples"]
        or int(selected.sum()) != expected.get("predicted_high", expected.get("selected"))
        or int((selected & labels).sum()) != expected["true_positive"]
        or abs(actual - expected["average_precision"]) > 1e-4
    ):
        raise ValueError("ONNX replay diverged from the frozen evaluation")
    return {"samples": len(labels), "average_precision": actual, "onnx_sha256": model["onnx"]["sha256"]}


def replay(data_root: Path, run: Path, at: str | None = None) -> dict:
    packet = read_public_indicators(run / "indicators.json")
    if packet["schema_version"] != 2:
        raise ValueError("This replay needs the trained public study")
    manifest, comparison = verified_manifest(data_root)
    field, _ = field_cohorts(manifest, comparison)
    erie = packet["field_transfer"]
    session = load_model(run, "erie", erie)
    rows = field["forward"]
    field_metrics = _verify_scores(
        np.array([score(session, r["values"]) for r in rows]),
        np.array([r["target"] for r in rows]), erie,
    )

    windows, audit = buoy_windows(data_root)
    proxy = packet["buoy_transfer"]
    if audit != proxy["audit"]:
        raise ValueError("Buoy replay source or cohort drift")
    selected = set(independent_origins(windows))
    at = at or proxy["forecasts_minutes"]["30"]["example"]["observed_at"]
    results = {}
    for horizon in HORIZONS:
        model = proxy["forecasts_minutes"][str(horizon)]
        session = load_model(run, f"buoy-{horizon}m", model)
        rows = windows[horizon]["forward"]
        positions = {r["id"]: i for i, r in enumerate(rows)}
        if at not in positions:
            raise ValueError("Choose a complete held-out origin with both later observations")
        labels = np.array([r["target"] for r in rows])
        scores = np.array([score(session, r["values"]) for r in rows])
        current = np.array([r["current_fnu"] for r in rows])
        mask = np.array([r["id"] in selected for r in rows])
        rising = mask & labels & (current <= audit["cutoff_fnu"])
        index = positions[at]
        results[str(horizon)] = {
            **_verify_scores(scores, labels, model),
            "disjoint_windows": {
                "samples": len(selected),
                "lora_ap": float(average_precision_score(labels[mask], scores[mask])),
                "persistence_ap": float(average_precision_score(labels[mask], current[mask])),
                "new_rises": int(rising.sum()),
                "detected_rises": int((rising & (scores >= proxy["score_threshold"])).sum()),
            },
            "archive_example": {
                "printed_clock": at, "current_fnu": float(current[index]),
                "score": float(scores[index]), "score_threshold": proxy["score_threshold"],
                "distance_to_threshold_fnu": audit["cutoff_fnu"] - float(current[index]),
                "observed_later_fnu": rows[index]["future_fnu"],
            },
        }
    return {
        "scope": "Historical research only. Queensland buoy site and time zone unresolved.",
        "decision": packet["decision"], "evidence_sha256": packet["evidence_sha256"],
        "erie": field_metrics, "cutoff_fnu": audit["cutoff_fnu"], "buoy_minutes": results,
        "selection": "First common origin and each subsequent one at least 250 minutes later",
        "disjoint_dates": len({stamp[:10] for stamp in selected}),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path, required=True)
    parser.add_argument("--at", help="complete paired archive time, YYYY-MM-DDTHH:MM:SS")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    run = args.data_root / "models/public-indicator-study-v1"
    result = replay(args.data_root, run, args.at)
    write_receipt(args.output, result)
    print(args.output)


if __name__ == "__main__":
    main()
