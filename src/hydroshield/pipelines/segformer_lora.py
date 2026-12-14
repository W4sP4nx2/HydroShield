"""Low-rank updates for the SegFormer attention query and value projections."""

from pathlib import Path

import torch
from safetensors.torch import save_file
from torch import nn


class LoRALinear(nn.Module):
    def __init__(self, base: nn.Linear, rank: int) -> None:
        super().__init__()
        if not 0 < rank < min(base.in_features, base.out_features):
            raise ValueError("LoRA rank must be smaller than each projection dimension")
        self.base = base.requires_grad_(False)
        self.rank = rank
        self.scale = 2.0
        options = {"device": base.weight.device, "dtype": base.weight.dtype}
        self.lora_down = nn.Linear(base.in_features, rank, bias=False, **options)
        self.lora_up = nn.Linear(rank, base.out_features, bias=False, **options)
        nn.init.zeros_(self.lora_up.weight)

    def forward(self, values: torch.Tensor) -> torch.Tensor:
        return self.base(values) + self.scale * self.lora_up(self.lora_down(values))


def _replace(root: nn.Module, name: str, child: nn.Module) -> None:
    parent, _, member = name.rpartition(".")
    setattr(root.get_submodule(parent), member, child)


def inject_encoder_lora(encoder: nn.Module, rank: int) -> None:
    targets = [
        (name, layer)
        for name, layer in encoder.named_modules()
        if isinstance(layer, nn.Linear)
        and name.rsplit(".", maxsplit=1)[-1] in {"q_proj", "v_proj", "query", "value"}
    ]
    if not targets:
        raise ValueError(
            "SegFormer encoder does not expose attention query/value projections"
        )
    encoder.requires_grad_(False)
    for name, base in targets:
        _replace(encoder, name, LoRALinear(base, rank))


def save_adapter_and_merge(model: nn.Module, path: Path, checkpoint_id: str) -> None:
    """Keep the portable update and export a normal two-class SegFormer checkpoint."""
    layers = [
        (name, layer)
        for name, layer in model.named_modules()
        if isinstance(layer, LoRALinear)
    ]
    if not layers:
        raise ValueError("no LoRA layers were trained")
    state = {
        f"{name}.{key}.weight": getattr(layer, key).weight.detach().contiguous()
        for name, layer in layers
        for key in ("lora_down", "lora_up")
    }
    # The new binary head starts from random weights. Include its buffers and
    # parameters so the adapter can reproduce the selected segmentation model.
    state.update(
        {
            f"decode_head.{key}": value.contiguous()
            for key, value in model.decode_head.state_dict().items()
        }
    )
    rank = layers[0][1].rank
    save_file(
        state,
        path,
        metadata={
            "format": "hydroshield-segformer-attention-lora-v1",
            "base_checkpoint": checkpoint_id,
            "rank": str(rank),
            "alpha": str(2 * rank),
        },
    )
    with torch.no_grad():
        for name, layer in layers:
            layer.base.weight.add_(
                layer.lora_up.weight @ layer.lora_down.weight, alpha=layer.scale
            )
            _replace(model, name, layer.base)
