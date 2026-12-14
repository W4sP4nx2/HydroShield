"""Use the shared SegFormer trainer with a registered native TorchTPU device."""

from __future__ import annotations

import argparse
from dataclasses import replace
import json
from pathlib import Path
import sys
from typing import Any

import torch

from hydroshield.pipelines.train_segformer_mvp import (
    TrainSettings,
    configure_optimizer,
    main as train,
    train_epoch,
    write_cli_failure_report,
)
from hydroshield.pipelines.segformer_lora import LoRALinear

PROJECT_ROOT = Path(__file__).resolve().parents[3]


def require_native_tpu(torch_module: Any = torch) -> torch.device:
    """Return the native TorchTPU device or fail before model construction."""
    accelerator = getattr(torch_module, "accelerator", None)
    if accelerator is None or not accelerator.is_available():
        raise RuntimeError(
            "a native PyTorch accelerator is unavailable; install torch_tpu in a "
            "Colab TPU runtime, restart the runtime, and rerun the TPU check"
        )
    current = accelerator.current_accelerator()
    device_type = getattr(current, "type", str(current).split(":", maxsplit=1)[0])
    if device_type != "tpu":
        raise RuntimeError(
            f"the current accelerator is {current!s}, not a TPU; select a Colab TPU runtime"
        )
    return torch_module.device("tpu")


def native_device() -> torch.device:
    try:
        import torch_tpu  # noqa: F401 - importing registers the native TPU backend
    except ImportError as exc:
        raise RuntimeError(
            "torch_tpu is unavailable. Select a native Colab TPU runtime and install its supported backend."
        ) from exc
    return require_native_tpu()


def generated_steps(device: torch.device) -> dict:
    """Exercise both optimizer paths on generated tensors before using a dataset."""
    from transformers import SegformerConfig, SegformerForSemanticSegmentation

    settings = TrainSettings.from_yaml(
        PROJECT_ROOT / "configs/colab_tpu_train.yaml", "overfit_gate"
    )
    generator = torch.Generator().manual_seed(20261206)
    labels = torch.zeros((2, 64, 64), dtype=torch.long)
    labels[:, 32:] = 1
    labels[:, :, 0] = 255
    batch = {
        "pixel_values": torch.randn((2, 3, 64, 64), generator=generator),
        "labels": labels,
    }
    results = {}
    for rank in (0, 8):
        config = SegformerConfig(num_labels=2, classifier_dropout_prob=0)
        model = SegformerForSemanticSegmentation(config).to(device)
        optimizer = configure_optimizer(model, replace(settings, lora_rank=rank))
        before = model.decode_head.classifier.weight.detach().cpu().clone()
        loss, gradients = train_epoch(model, [batch], optimizer, device)
        decoder_updated = not torch.equal(
            before, model.decode_head.classifier.weight.detach().cpu()
        )
        adapters_updated = [
            bool(layer.lora_up.weight.detach().cpu().count_nonzero())
            for layer in model.modules()
            if isinstance(layer, LoRALinear)
        ]
        if not decoder_updated or (
            rank and (not adapters_updated or not all(adapters_updated))
        ):
            raise RuntimeError(
                f"synthetic optimizer step did not update the expected parameters for rank {rank}"
            )
        results["lora" if rank else "full"] = {
            "rank": rank,
            "loss": loss,
            "gradients": gradients,
            "decoder_updated": decoder_updated,
            "updated_projections": len(adapters_updated),
        }
    return results


def preflight(output: Path) -> None:
    device = native_device()
    if device.type != "tpu":
        raise RuntimeError("refusing to record a TPU preflight for another device")
    report = {
        "evidence_class": "generated_fixture_only",
        "torch_version": str(torch.__version__),
        "native_devices_visible": torch.accelerator.device_count(),
        "optimizer_probes": generated_steps(device),
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, indent=2, allow_nan=False)
        stream.write("\n")
    print(f"Wrote the native TPU synthetic preflight to {output}")


def main() -> None:
    if sys.argv[1:2] == ["preflight"]:
        parser = argparse.ArgumentParser(
            description="Exercise both SegFormer optimizer paths on a native TPU"
        )
        parser.add_argument("--output", type=Path, required=True)
        preflight(parser.parse_args(sys.argv[2:]).output)
        return
    train(device_factory=native_device)


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        write_cli_failure_report(error, sys.argv[1:])
        raise
