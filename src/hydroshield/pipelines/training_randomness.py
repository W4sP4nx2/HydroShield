"""Weights-only-safe epoch-boundary training random state."""

from __future__ import annotations

from collections.abc import Mapping
import platform
import random
from typing import Any

import numpy as np
import torch


def _device_fingerprint(device: torch.device) -> dict[str, Any]:
    details: dict[str, Any] = {
        "platform": platform.system(),
        "architecture": platform.machine(),
        "python": platform.python_version(),
        "torch": str(torch.__version__),
        "numpy": np.__version__,
        "device_type": device.type,
        "deterministic_algorithms": torch.are_deterministic_algorithms_enabled(),
        "cpu_threads": torch.get_num_threads(),
    }
    if device.type == "cuda":
        details.update(
            cuda=torch.version.cuda,
            cudnn=torch.backends.cudnn.version(),
            devices=[
                (torch.cuda.get_device_name(index), torch.cuda.get_device_capability(index))
                for index in range(torch.cuda.device_count())
            ],
        )
    return details


def capture_random_state(
    device: torch.device, generators: Mapping[str, torch.Generator],
) -> dict[str, Any]:
    algorithm, keys, position, has_gauss, cached = np.random.get_state()
    state: dict[str, Any] = {
        "runtime": _device_fingerprint(device),
        "python": random.getstate(),
        "numpy": (algorithm, keys.tolist(), position, has_gauss, cached),
        "torch_cpu": torch.get_rng_state(),
        "loader_generators": {name: item.get_state() for name, item in generators.items()},
    }
    if device.type == "cuda":
        state["accelerator"] = torch.cuda.get_rng_state_all()
    elif device.type == "mps":
        state["accelerator"] = torch.mps.get_rng_state()
    return state


def validate_random_state(
    state: Mapping[str, Any], device: torch.device, generators: Mapping[str, torch.Generator],
) -> None:
    if state.get("runtime") != _device_fingerprint(device):
        raise ValueError("checkpoint belongs to a different training runtime")
    saved = state.get("loader_generators")
    if not isinstance(saved, dict) or saved.keys() != generators.keys():
        raise ValueError("checkpoint loader generators differ from the training run")
    if device.type == "cuda" and len(state.get("accelerator", ())) != torch.cuda.device_count():
        raise ValueError("checkpoint CUDA random state does not match the visible devices")


def restore_random_state(
    state: Mapping[str, Any], device: torch.device, generators: Mapping[str, torch.Generator],
) -> None:
    random.setstate(state["python"])
    algorithm, keys, position, has_gauss, cached = state["numpy"]
    np.random.set_state((algorithm, np.asarray(keys, dtype=np.uint32), position, has_gauss, cached))
    torch.set_rng_state(state["torch_cpu"].cpu())
    for name, generator in generators.items():
        generator.set_state(state["loader_generators"][name].cpu())
    if device.type == "cuda":
        torch.cuda.set_rng_state_all([value.cpu() for value in state["accelerator"]])
    elif device.type == "mps":
        torch.mps.set_rng_state(state["accelerator"].cpu())
