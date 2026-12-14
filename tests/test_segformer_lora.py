from pathlib import Path

import numpy as np
import onnxruntime
import pytest
import torch
from safetensors import safe_open
from safetensors.torch import load_file
from transformers import SegformerConfig, SegformerForSemanticSegmentation

from hydroshield.pipelines.segformer_lora import LoRALinear, save_adapter_and_merge
from hydroshield.pipelines.train_segformer_mvp import (
    SegformerEdgeExport,
    TrainSettings,
    combined_loss,
    configure_optimizer,
    export_fixed_onnx,
)


def test_selected_lora_profile_updates_and_exports_synthetic_b0(tmp_path: Path):
    config = SegformerConfig(num_labels=2)
    before_threads = torch.get_num_threads()
    torch.set_num_threads(1)
    try:
        torch.manual_seed(1234)
        model = SegformerForSemanticSegmentation(config).eval()
        plain = {key: value.clone() for key, value in model.state_dict().items()}
        image = torch.randn(2, 3, 64, 64)
        labels = torch.zeros((2, 64, 64), dtype=torch.long)
        labels[:, 32:, :] = 1
        labels[:, :, :3] = 255
        settings = TrainSettings.from_yaml(
            Path("configs/kaggle_train.yaml"), "warm_training"
        )
        assert settings.lora_rank == 8
        original = model(pixel_values=image).logits.detach()
        optimizer = configure_optimizer(model, settings)
        torch.testing.assert_close(model(pixel_values=image).logits, original)
        loss = combined_loss(model(pixel_values=image).logits, labels)
        loss.backward()
        assert torch.isfinite(loss)
        optimizer.step()
        assert all(
            not layer.base.weight.requires_grad and layer.base.weight.grad is None
            for layer in model.modules()
            if isinstance(layer, LoRALinear)
        )
        assert any(
            torch.count_nonzero(layer.lora_up.weight)
            for layer in model.modules()
            if isinstance(layer, LoRALinear)
        )
        trained = model(pixel_values=image).logits.detach()
        adapter = tmp_path / "adapter.safetensors"
        save_adapter_and_merge(model, adapter, "synthetic-segformer@fixture")
        torch.testing.assert_close(model(pixel_values=image).logits, trained)
        assert not any(isinstance(layer, LoRALinear) for layer in model.modules())
        with safe_open(adapter, framework="pt") as saved:
            assert saved.metadata()["base_checkpoint"] == "synthetic-segformer@fixture"
            assert saved.metadata()["rank"] == "8"
        new_model = SegformerForSemanticSegmentation(config).eval()
        new_model.load_state_dict(plain)
        configure_optimizer(new_model, settings)
        loaded = load_file(adapter)
        missing, unexpected = new_model.load_state_dict(loaded, strict=False)
        assert not unexpected
        assert all(
            not key.startswith("decode_head.") and ".lora_" not in key
            for key in missing
        )
        torch.testing.assert_close(new_model(pixel_values=image).logits, trained)

        checkpoint = tmp_path / "checkpoint"
        model.save_pretrained(checkpoint, safe_serialization=True)
        reloaded = SegformerForSemanticSegmentation.from_pretrained(checkpoint).eval()
        torch.testing.assert_close(reloaded(pixel_values=image).logits, trained)
        artifact = tmp_path / "model.onnx"
        export_fixed_onnx(reloaded, artifact, image_size=64)
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = 1
        session = onnxruntime.InferenceSession(
            str(artifact), options, providers=["CPUExecutionProvider"]
        )
        with torch.inference_mode():
            expected = SegformerEdgeExport(reloaded)(image[:1])
        outputs = session.run(["logits", "embedding"], {"pixel_values": image[:1].numpy()})
        for reference, candidate in zip(expected, outputs, strict=True):
            np.testing.assert_allclose(reference.numpy(), candidate, atol=1e-5, rtol=0)
    finally:
        torch.set_num_threads(before_threads)


def test_lora_rejects_incompatible_rank():
    with pytest.raises(ValueError, match="projection dimension"):
        LoRALinear(torch.nn.Linear(8, 8), 8)
