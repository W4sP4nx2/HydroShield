"""Freeze the two supervised USGS rise models before any held-out data are read."""

from __future__ import annotations

from datetime import UTC, datetime
from hashlib import sha256
import json
from pathlib import Path
from statistics import quantiles
from tempfile import TemporaryDirectory

import numpy as np
from safetensors.torch import load_file
import torch

from hydroshield.cli.replay_intake import write_receipt
from hydroshield.cli.replay_public_onnx import load_model, score
from hydroshield.evaluation.rise_replay import Origin, dispatch, origins, outcome
from hydroshield.evaluation.usgs_buoy_transfer import year_source
from hydroshield.pipelines.train_erie_field_lora import (
    FieldNetwork, ONNX_TOLERANCE, _adapt, _probabilities, fit_transfer,
)


PROTOCOL_SHA256 = "d53352cfb622b965dac77ce661dc1e4345ac87a10eca8bc96467a0a1428de4ea"
SPLIT_AT = datetime(2024, 10, 1, tzinfo=UTC)


def _labels(data: dict, queue: list[Origin], cutoff: float, minutes: int) -> tuple[list, dict]:
    rows = []
    for row in queue:
        result = outcome(row.at, data, cutoff, minutes)
        if result.known:
            rows.append({"values": row.features, "target": result.crossing is not None})
    return rows, {
        "first_observation": min(data).isoformat(), "last_observation": max(data).isoformat(),
        "observations": len(data), "eligible_origins": len(queue), "known": len(rows),
        "positive_windows": sum(row["target"] for row in rows),
        "unknown": len(queue) - len(rows),
    }


def _linear(spec: dict, x: np.ndarray) -> np.ndarray:
    features = (x.astype(np.float64) - spec["mean"]) / spec["scale"]
    logits = features @ np.array(spec["coefficient"]) + spec["intercept"]
    return np.exp(-np.logaddexp(0, -logits))


def predictions(run: Path, model: dict, queue: list[Origin], minutes: int) -> tuple[dict, dict]:
    """Recheck every file, then compare CPU ONNX and PyTorch at the actual trigger."""
    prefix = f"rise-{minutes}m"
    session = load_model(run, prefix, model)
    state = load_file(run / f"{prefix}-base.safetensors")
    base = FieldNetwork(state["mean"], state["scale"])
    base.load_state_dict(state)
    restored = _adapt(base)
    adapter = load_file(run / f"{prefix}-adapter.safetensors")
    if set(adapter) != {k for k, p in restored.named_parameters() if p.requires_grad}:
        raise ValueError("Expected only the frozen study's low-rank adapter tensors")
    restored.load_state_dict({**restored.state_dict(), **adapter})
    x = torch.tensor([r.features for r in queue], dtype=torch.float32)
    original = _probabilities(restored, x)
    onnx = np.asarray([score(session, row.features) for row in queue])
    error = float(np.max(np.abs(original - onnx)))
    if not np.isfinite(error) or error > ONNX_TOLERANCE:
        raise ValueError("Rise graph failed ONNX score parity")
    results = {
        "current": np.asarray([row.current for row in queue]),
        "slope": np.asarray([row.features[1] for row in queue]),
        "base": _probabilities(base, x).astype(float),
        "logistic": _linear(model["logistic"], x.numpy()),
        "lora": onnx,
    }
    parity = {"samples": len(queue), "maximum_absolute_error": error}
    if "triggers" in model:
        trigger = model["triggers"]["lora"]
        changed = int(np.count_nonzero((original.astype(float) >= trigger) != (onnx >= trigger)))
        if changed or dispatch(queue, original.astype(float), trigger) != dispatch(queue, onnx, trigger):
            raise ValueError("Rise graph changed the frozen review policy")
        parity["changed_decisions"] = changed
    return results, parity


def _fit_horizon(splits: dict, queues: dict, cutoff: float, minutes: int, run: Path) -> dict:
    cohorts, summaries = {}, {}
    for label, readings in splits.items():
        rows, summaries[label] = _labels(readings, queues[label], cutoff, minutes)
        if not rows or (label != "calibrate" and {r["target"] for r in rows} != {False, True}):
            raise ValueError("Missing development labels or classes")
        # The helper's 'forward' tensors serve only as a parity check on calibration examples.
        cohorts["forward" if label == "calibrate" else label] = rows
    model, reference, _ = fit_transfer(cohorts, run, f"rise-{minutes}m", save_linear=True)
    calibration = queues["calibrate"]
    values, parity = predictions(run, model, calibration, minutes)
    mask = [outcome(r.at, splits["calibrate"], cutoff, minutes).known for r in calibration]
    for name in ("logistic", "base", "lora"):
        if not np.allclose(values[name][mask], reference[name], atol=ONNX_TOLERANCE, rtol=0):
            raise ValueError("Restored calibration scores differ from the original model")
    return {
        **model, "partitions": summaries, "calibration_parity": parity,
        "triggers": {name: float(np.quantile(v, .95)) for name, v in values.items()},
    }


def fit(data_root: Path, run: Path) -> dict:
    # Deliberately read no test series, even for score normalization.
    base, _, first = year_source(data_root, 2023)
    later, _, second = year_source(data_root, 2024)
    if first["series"] != second["series"] or max(base) >= min(later):
        raise ValueError("USGS development data must use one series in separate years")
    cutoff = quantiles(base.values(), n=100, method="inclusive")[94]
    splits = {
        "base": base,
        "adapt": {k: v for k, v in later.items() if k < SPLIT_AT},
        "calibrate": {k: v for k, v in later.items() if k >= SPLIT_AT},
    }
    queues = {key: origins(part, cutoff) for key, part in splits.items()}
    return {
        "schema_version": 1, "status": "RESEARCH_ONLY", "deployment_authorized": False,
        "protocol_sha256": PROTOCOL_SHA256, "sources": [first, second],
        "cutoff_fnu": cutoff, "features": ["log1p_fnu", "log_change_30m", "log_change_120m"],
        "target": "First observed transition strictly above cutoff within horizon from a low origin",
        "policy": "First eligible score >= calibration p95 each UTC day per horizon and method",
        "models": {str(m): _fit_horizon(splits, queues, cutoff, m, run) for m in (30, 120)},
    }


def freeze(data_root: Path, destination: Path) -> str:
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(destination)
    with TemporaryDirectory(prefix=".rise-", dir=destination.parent) as temp:
        run = Path(temp)
        manifest = fit(data_root, run)
        output = run / "frozen.json"
        write_receipt(output, manifest)
        digest = sha256(output.read_bytes()).hexdigest()
        if destination.exists() or destination.is_symlink():
            raise FileExistsError(destination)
        run.rename(destination)
    return digest


def read_frozen(run: Path, expected: str) -> dict:
    raw = (run / "frozen.json").read_bytes()
    if sha256(raw).hexdigest() != expected:
        raise ValueError("Frozen study digest mismatch")
    manifest = json.loads(raw)
    if (
        manifest["protocol_sha256"] != PROTOCOL_SHA256 or manifest["status"] != "RESEARCH_ONLY"
        or manifest["deployment_authorized"] is not False or set(manifest["models"]) != {"30", "120"}
    ):
        raise ValueError("Unexpected trial scope")
    return manifest
