from __future__ import annotations

import sys
from types import SimpleNamespace

import pytest
import torch

from hydroshield.pipelines.train_segformer_tpu import require_native_tpu
from hydroshield.pipelines import train_segformer_tpu


class FakeAccelerator:
    def __init__(self, *, available: bool, device_type: str) -> None:
        self.available = available
        self.device_type = device_type

    def is_available(self) -> bool:
        return self.available

    def current_accelerator(self):
        return SimpleNamespace(type=self.device_type)


class FakeTorch:
    def __init__(self, accelerator: FakeAccelerator | None) -> None:
        self.accelerator = accelerator

    @staticmethod
    def device(name: str) -> torch.device:
        assert name == "tpu"
        return torch.device("cpu")


def test_native_tpu_guard_returns_registered_device() -> None:
    fake = FakeTorch(FakeAccelerator(available=True, device_type="tpu"))
    assert require_native_tpu(fake).type == "cpu"


def test_native_tpu_guard_rejects_missing_accelerator() -> None:
    with pytest.raises(RuntimeError, match="unavailable"):
        require_native_tpu(FakeTorch(None))


def test_native_tpu_guard_rejects_non_tpu_accelerator() -> None:
    fake = FakeTorch(FakeAccelerator(available=True, device_type="cuda"))
    with pytest.raises(RuntimeError, match="not a TPU"):
        require_native_tpu(fake)


def test_tpu_runner_checks_authorization_before_opening_the_device(monkeypatch, capsys):
    def unexpected_device_call():
        pytest.fail("device setup ran before the CLI authorization gate")

    monkeypatch.setattr(train_segformer_tpu, "native_device", unexpected_device_call)
    monkeypatch.setattr(sys, "argv", ["segformer", "overfit", "--manifest", "manifest.csv",
                                    "--config", "configs/colab_tpu_train.yaml", "--contract",
                                    "configs/data_contract.yaml", "--output-dir", "unused"])
    with pytest.raises(SystemExit) as exc:
        train_segformer_tpu.main()
    assert exc.value.code == 2
    assert "requires --authorization" in capsys.readouterr().err


def test_generated_probe_updates_both_paths_on_cpu():
    previous_threads = torch.get_num_threads()
    torch.set_num_threads(1)
    try:
        result = train_segformer_tpu.generated_steps(torch.device("cpu"))
    finally:
        torch.set_num_threads(previous_threads)
    assert result["full"]["gradients"]["nonzero"] and result["full"]["decoder_updated"]
    assert result["lora"]["gradients"]["finite"] and result["lora"]["decoder_updated"]
    assert result["lora"]["updated_projections"] == 16


def test_tpu_preflight_refuses_a_cpu_receipt(tmp_path, monkeypatch):
    monkeypatch.setattr(train_segformer_tpu, "native_device", lambda: torch.device("cpu"))
    target = tmp_path / "TPU_PREFLIGHT.json"
    with pytest.raises(RuntimeError, match="another device"):
        train_segformer_tpu.preflight(target)
    assert not target.exists()
