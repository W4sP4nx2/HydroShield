"""A fixed, exploratory supervised transfer study on historical Lake Erie field readings."""

from __future__ import annotations

from copy import deepcopy
from datetime import UTC, datetime
from importlib.metadata import version
import json
from pathlib import Path

import numpy as np
from safetensors.torch import load_file, save_file
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
import torch
from torch import nn

from hydroshield.evaluation.lake_erie_chlorophyll_pilot import (
    FROZEN_PROBABILITY_THRESHOLD, _gain_interval, _metrics,
)
from hydroshield.evaluation.lake_erie_pilot_manifest import FIELD_COLUMNS, TEST_STATIONS
from hydroshield.evaluation.public_water_replay import field_cohorts, verified_manifest
from hydroshield.pipelines.prepare_satellite_context import sha256_file
from hydroshield.pipelines.segformer_lora import LoRALinear

# Set once for this retrospective study. No model selection uses the forward cohort.
SEED = 42
RANK = 2
BASE_STEPS = 100
ADAPT_STEPS = 40
LEARNING_RATE = 0.01
ONNX_TOLERANCE = 1e-5


class FieldNetwork(nn.Module):
    def __init__(self, mean: torch.Tensor, scale: torch.Tensor):
        super().__init__()
        self.register_buffer("mean", mean)
        self.register_buffer("scale", scale)
        self.input_layer = nn.Linear(len(mean), 16)
        self.hidden = nn.Linear(16, 16)
        self.output_layer = nn.Linear(16, 1)

    def forward(self, fields: torch.Tensor) -> torch.Tensor:
        normalized = (fields - self.mean) / self.scale
        features = torch.relu(self.input_layer(normalized))
        return self.output_layer(torch.relu(self.hidden(features))).squeeze(-1)


def _tensors(rows: list[dict]) -> tuple[torch.Tensor, torch.Tensor]:
    fields = torch.tensor([row["values"] for row in rows], dtype=torch.float32)
    labels = torch.tensor([row["target"] for row in rows], dtype=torch.float32)
    return fields, labels


def _fit(model: nn.Module, rows: list[dict], steps: int) -> dict:
    x, y = _tensors(rows)
    trainable = [param for param in model.parameters() if param.requires_grad]
    optimizer = torch.optim.Adam(trainable, lr=LEARNING_RATE)
    objective = nn.BCEWithLogitsLoss()
    losses, norms = [], []
    for _ in range(steps):
        optimizer.zero_grad(set_to_none=True)
        loss = objective(model(x), y)
        loss.backward()
        norm = torch.nn.utils.clip_grad_norm_(trainable, max_norm=5, error_if_nonfinite=True)
        if not torch.isfinite(loss) or norm <= 0:
            raise ValueError("Training requires finite loss and a nonzero gradient")
        losses.append(loss.item())
        norms.append(norm.item())
        optimizer.step()
    with torch.no_grad():
        last = objective(model(x), y).item()
    if not np.isfinite(last) or last >= losses[0]:
        raise ValueError("Training failed to reduce the loss")
    return {
        "trainable_parameters": sum(p.numel() for p in trainable),
        "steps": steps, "initial_loss": losses[0], "final_loss": last,
        "minimum_gradient_norm": min(norms), "maximum_gradient_norm": max(norms),
    }


def _adapt(base: FieldNetwork) -> FieldNetwork:
    adapted = deepcopy(base).requires_grad_(False)
    adapted.hidden = LoRALinear(adapted.hidden, RANK)
    return adapted


def _probabilities(model: nn.Module, fields: torch.Tensor) -> np.ndarray:
    with torch.inference_mode():
        return torch.sigmoid(model.eval()(fields)).numpy()


def _export(model: FieldNetwork, path: Path, fields: torch.Tensor) -> dict:
    import onnx
    import onnxruntime as ort

    wrapper = nn.Sequential(model, nn.Sigmoid()).eval()
    with torch.inference_mode():
        torch.onnx.export(
            wrapper, (fields[:1],), path, input_names=["fields"], output_names=["score"],
            opset_version=18, dynamo=True, external_data=False,
        )
    # Torch stores absolute training paths in debug metadata on the graph nodes.
    graph = onnx.load(path)
    for node in graph.graph.node:
        node.ClearField("metadata_props")
    onnx.checker.check_model(graph)
    onnx.save(graph, path)
    options = ort.SessionOptions()
    options.intra_op_num_threads = 1
    session = ort.InferenceSession(str(path), options, providers=["CPUExecutionProvider"])
    reference = _probabilities(model, fields)
    actual = np.array([
        session.run(["score"], {"fields": vector[None, :]})[0].item()
        for vector in fields.numpy()
    ])
    error = float(np.max(np.abs(reference - actual)))
    changed = np.count_nonzero(
        (reference >= FROZEN_PROBABILITY_THRESHOLD) != (actual >= FROZEN_PROBABILITY_THRESHOLD)
    )
    if not np.isfinite(error) or error > ONNX_TOLERANCE or changed:
        raise ValueError("ONNX export failed score or classification parity")
    return {
        "sha256": sha256_file(path), "opset": 18, "samples": len(fields),
        "maximum_absolute_error": error, "tolerance": ONNX_TOLERANCE,
        "changed_classifications": int(changed), "provider": "CPUExecutionProvider",
    }


def _summarize(rows: list[dict]) -> dict:
    dates = {r["date"] for r in rows}
    return {
        "samples": len(rows), "visit_days": len(dates),
        "first_day": min(dates), "last_day": max(dates),
        "stations": sorted({r["site"] for r in rows}),
        "higher_samples": sum(r["target"] for r in rows),
        "median_turbidity_ntu": float(np.median([r["values"][0] for r in rows])),
    }


def _check_partitions(cohorts: dict) -> None:
    previous = {"id": set(), "date": set(), "values": set()}
    for role, size in (("base", 198), ("adapt", 81), ("forward", 67)):
        rows = cohorts[role]
        if len(rows) != size or {r["target"] for r in rows} != {True, False}:
            raise ValueError(f"Unexpected {role} cohort size or class support")
        for key in previous:
            current = {tuple(r[key]) if key == "values" else r[key] for r in rows}
            if current & previous[key]:
                raise ValueError(f"Cross-split overlap in {key}")
            previous[key].update(current)
    training_sites = {row["site"] for row in cohorts["base"] + cohorts["adapt"]}
    if training_sites & TEST_STATIONS or {r["site"] for r in cohorts["forward"]} != TEST_STATIONS:
        raise ValueError("Field transfer requires two separate reserved stations")


def _matched_review_counts(y: np.ndarray, predictions: dict[str, np.ndarray]) -> list[dict]:
    """Secondary diagnostic at the two observed workloads, with no cutoff tuning."""
    sizes = {int((predictions[name] >= FROZEN_PROBABILITY_THRESHOLD).sum()) for name in ("logistic", "lora")}
    comparisons = []
    for size in sorted(sizes):
        captured = {}
        for name, scores in predictions.items():
            order = np.argsort(-scores, kind="stable")
            # A tied score at the boundary leaves top-k membership ambiguous.
            tied = 0 < size < len(y) and scores[order[size - 1]] == scores[order[size]]
            captured[name] = None if tied else int(y[order[:size]].sum())
        comparisons.append({"review_count": size, "higher_samples_captured": captured})
    return comparisons


def fit_transfer(
    cohorts: dict, destination: Path, prefix: str, *, save_linear: bool = False,
) -> tuple[dict, dict, np.ndarray]:
    """Fit the three-input network, freeze its parameters and adapt only the hidden projection."""
    early, later, forward = (cohorts[role] for role in ("base", "adapt", "forward"))
    initial, _ = _tensors(early)
    held_x, held_y = _tensors(forward)
    scale = initial.std(dim=0, unbiased=False)
    if not (torch.isfinite(scale) & (scale > 0)).all():
        raise ValueError("Invalid development-only scaling")
    base_file = destination / f"{prefix}-base.safetensors"
    adapter_file = destination / f"{prefix}-adapter.safetensors"
    graph_file = destination / f"{prefix}-field.onnx"
    for path in (base_file, adapter_file, graph_file):
        if path.exists() or path.is_symlink():
            raise FileExistsError(path)
    with torch.random.fork_rng(devices=[]):
        torch.manual_seed(SEED)
        base = FieldNetwork(initial.mean(dim=0), scale)
        base_run = _fit(base, early, BASE_STEPS)
        save_file(base.state_dict(), base_file)
        adapted = _adapt(base)
        adapt_run = _fit(adapted, later, ADAPT_STEPS)
        adapter_state = {k: p.detach() for k, p in adapted.named_parameters() if p.requires_grad}
        metadata = {"base_sha256": sha256_file(base_file), "rank": RANK, "scale": adapted.hidden.scale}
        save_file(adapter_state, adapter_file, metadata={"transfer": json.dumps(metadata, sort_keys=True)})
        restored_base = FieldNetwork(base.mean, base.scale)
        restored_base.load_state_dict(load_file(base_file))
        restored = _adapt(restored_base)
        restored.load_state_dict({**restored.state_dict(), **load_file(adapter_file)})
        if not all(torch.equal(v, restored.state_dict()[k]) for k, v in adapted.state_dict().items()):
            raise ValueError("Base and adapter reload differs from fitted model")
    completed = datetime.now(UTC).isoformat()
    # The simple baseline uses the full development cohort on the same three fields.
    pooled_x, pooled_y = _tensors(early + later)
    logistic = make_pipeline(StandardScaler(), LogisticRegression(C=1, max_iter=1000))
    logistic.fit(pooled_x.numpy(), pooled_y.numpy())
    predictions = {
        "base": _probabilities(base, held_x),
        "lora": _probabilities(restored, held_x),
        "logistic": logistic.predict_proba(held_x.numpy())[:, 1],
    }
    export = _export(restored, graph_file, held_x)
    y = held_y.numpy().astype(bool)
    extra = {}
    if save_linear:
        scaler, linear = logistic.steps[0][1], logistic.steps[1][1]
        extra["logistic"] = {
            "mean": scaler.mean_.tolist(), "scale": scaler.scale_.tolist(),
            "coefficient": linear.coef_[0].tolist(), "intercept": float(linear.intercept_[0]),
        }
    return {
        **extra, "training_completed_at_utc": completed,
        "architecture": [3, 16, 16, 1], "hidden_activation": "ReLU",
        "seed": SEED, "optimizer": "full-batch Adam", "learning_rate": LEARNING_RATE,
        "base": {**base_run, "sha256": sha256_file(base_file)},
        "adapter": {**adapt_run, "rank": RANK, "scale": adapted.hidden.scale, "sha256": sha256_file(adapter_file)},
        "onnx": export,
        "packages": {name: version(name) for name in (
            "torch", "onnx", "onnxruntime", "safetensors", "numpy", "scikit-learn"
        )},
    }, predictions, y


def train(data_root: Path, destination: Path) -> dict:
    """Write a frozen base, portable adapter and ONNX in a private run directory."""
    manifest, comparison = verified_manifest(data_root)
    cohorts, excluded = field_cohorts(manifest, comparison)
    _check_partitions(cohorts)
    training, predictions, y = fit_transfer(cohorts, destination, "erie")
    forward = cohorts["forward"]
    dates = [r["date"] for r in forward]
    return {
        "scope": "Historical Lake Erie field-only chlorophyll-a prioritization",
        "status": "RESEARCH_ONLY", "deployment_authorized": False,
        **training,
        "manifest_sha256": comparison["manifest_sha256"],
        "target_cutoff_ug_per_l": comparison["target_cutoff_ug_per_l"],
        "score_threshold": FROZEN_PROBABILITY_THRESHOLD,
        "feature_order": list(FIELD_COLUMNS), "units": FIELD_COLUMNS,
        "cohorts": {k: _summarize(rows) for k, rows in cohorts.items()},
        "exclusions": excluded,
        "constant_score_ap": float(y.mean()),
        "metrics": {k: _metrics(y, v) for k, v in predictions.items()},
        "matched_workloads": _matched_review_counts(y, predictions),
        "lora_ap_gain_intervals": {
            name: _gain_interval(y, predictions[name], predictions["lora"], dates)
            for name in ("base", "logistic")
        },
    }
