from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

import numpy as np
import torch
from torch import nn

from hydroshield.evaluation.metrics import segmentation_metrics


@dataclass(frozen=True)
class GradientReport:
    finite: bool
    nonzero: bool
    total_l2_norm: float
    tensors_with_gradients: int
    trainable_tensors: int

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def inspect_gradients(model: nn.Module) -> GradientReport:
    squared_norm = 0.0
    finite = True
    nonzero = False
    tensors_with_gradients = 0
    trainable_tensors = 0
    for parameter in model.parameters():
        if not parameter.requires_grad:
            continue
        trainable_tensors += 1
        if parameter.grad is None:
            continue
        tensors_with_gradients += 1
        gradient = parameter.grad.detach()
        finite = finite and bool(torch.isfinite(gradient).all().item())
        norm = float(torch.linalg.vector_norm(gradient.float()).item())
        squared_norm += norm * norm
        nonzero = nonzero or norm > 0.0
    return GradientReport(
        finite=finite,
        nonzero=nonzero,
        total_l2_norm=squared_norm**0.5,
        tensors_with_gradients=tensors_with_gradients,
        trainable_tensors=trainable_tensors,
    )


def validate_training_batch(pixel_values: torch.Tensor, labels: torch.Tensor) -> None:
    if pixel_values.ndim != 4 or pixel_values.shape[1] != 3:
        raise ValueError("pixel_values must have shape [batch, 3, height, width]")
    if labels.ndim != 3 or labels.shape[0] != pixel_values.shape[0]:
        raise ValueError("labels must have shape [batch, height, width]")
    if labels.shape[-2:] != pixel_values.shape[-2:]:
        raise ValueError("image and label spatial shapes must match")
    if not torch.isfinite(pixel_values).all():
        raise ValueError("pixel_values contain non-finite values")
    values = set(int(value) for value in torch.unique(labels).cpu().tolist())
    if not values <= {0, 1, 255}:
        raise ValueError(f"labels must contain only 0, 1 and 255; got {sorted(values)}")
    if not torch.any(labels != 255):
        raise ValueError("batch contains no valid label pixels")


def trivial_mask_baselines(labels: np.ndarray, *, ignore_value: int = 255) -> dict[str, Any]:
    truth = np.asarray(labels)
    return {
        "all_background": segmentation_metrics(
            truth, np.zeros_like(truth), ignore_value=ignore_value
        ),
        "all_water": segmentation_metrics(
            truth, np.ones_like(truth), ignore_value=ignore_value
        ),
    }
