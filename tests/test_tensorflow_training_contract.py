from __future__ import annotations

from pathlib import Path

from hydroshield.pipelines.train_tensorflow_mvp import (
    TensorFlowTrainSettings,
    learning_curve_diagnostics,
)


def test_tensorflow_config_keeps_nvidia_and_overfit_gates() -> None:
    settings = TensorFlowTrainSettings.from_yaml(
        Path("configs/tensorflow_nvidia_train.yaml"), "overfit"
    )
    assert settings.require_nvidia_gpu is True
    assert settings.mixed_precision is True
    assert settings.overfit_samples == 10
    assert settings.epochs == 50
    assert settings.overfit_target_water_iou == 0.95
    assert settings.encoder_weights == "imagenet"
    assert settings.encoder_alpha == 0.5
    assert settings.unfreeze_last_layers == 30
    assert settings.gradient_accumulation_steps == 1


def test_warm_training_uses_freeze_then_accumulated_fine_tuning() -> None:
    settings = TensorFlowTrainSettings.from_yaml(
        Path("configs/tensorflow_nvidia_train.yaml"), "train"
    )
    assert settings.frozen_encoder_epochs == 3
    assert settings.unfreeze_last_layers == 30
    assert settings.gradient_accumulation_steps == 4
    assert settings.fine_tune_learning_rate < settings.learning_rate


def test_existing_pytorch_cuda_loader_pins_host_memory() -> None:
    source = Path(
        "src/hydroshield/pipelines/train_segformer_mvp.py"
    ).read_text(encoding="utf-8")
    assert "pin_memory=torch.cuda.is_available()" in source


def test_tensorflow_warm_path_requires_and_reports_untouched_test_split() -> None:
    source = Path(
        "src/hydroshield/pipelines/train_tensorflow_mvp.py"
    ).read_text(encoding="utf-8")
    assert "warm training requires a non-empty untouched test split" in source
    assert '"test_evaluation"' in source
    assert '"calibration_evaluation"' in source


def test_learning_curve_diagnostic_marks_late_validation_degradation() -> None:
    result = learning_curve_diagnostics(
        {
            "loss": [1.0, 0.6, 0.3],
            "val_loss": [0.9, 0.5, 0.7],
        },
        possible_overfit_relative_gap=0.05,
        minimum_relative_train_loss_reduction=0.20,
    )
    assert result["best_validation_epoch"] == 2
    assert result["possible_overfit"] is True
    assert result["possible_underfit"] is False
    assert result["interpretation"] == "diagnostic_only_not_a_release_decision"


def test_learning_curve_diagnostic_marks_weak_training_reduction() -> None:
    result = learning_curve_diagnostics(
        {"loss": [1.0, 0.98], "val_loss": [1.0, 0.99]},
        possible_overfit_relative_gap=0.05,
        minimum_relative_train_loss_reduction=0.20,
    )
    assert result["possible_underfit"] is True


def test_water_iou_excludes_ignored_pixels_when_keras_available() -> None:
    """A false-positive in an ignored pixel must not reduce the reported IoU."""
    from types import SimpleNamespace
    import numpy as np
    import pytest
    keras = pytest.importorskip("keras")
    from hydroshield.pipelines.train_tensorflow_mvp import _compile_model

    inputs = keras.Input(shape=(1, 2, 1))
    model = keras.Model(inputs, keras.layers.Activation("linear")(inputs))
    settings = TensorFlowTrainSettings.from_yaml(
        Path("configs/tensorflow_nvidia_train.yaml"), "overfit"
    )
    _compile_model(SimpleNamespace(keras=keras), model, settings, 0.001)
    logits = np.array([[[[10.0], [10.0]]]], dtype=np.float32)
    target = np.array([[[[1.0], [0.0]]]], dtype=np.float32)
    valid = np.array([[[[1.0], [0.0]]]], dtype=np.float32)
    result = model.evaluate(logits, target, sample_weight=valid, verbose=0, return_dict=True)
    assert result["water_iou"] == pytest.approx(1.0, abs=1e-6)


def test_masked_loss_uses_only_valid_pixels_when_keras_available() -> None:
    import numpy as np
    import pytest
    from types import SimpleNamespace
    from hydroshield.pipelines.train_tensorflow_mvp import _compile_model

    keras = pytest.importorskip("keras")
    inputs = keras.Input(shape=(1, 2, 1))
    model = keras.Model(inputs, keras.layers.Activation("linear")(inputs))
    settings = TensorFlowTrainSettings.from_yaml(
        Path("configs/tensorflow_nvidia_train.yaml"), "overfit"
    )
    _compile_model(SimpleNamespace(keras=keras), model, settings, 0.001)
    target = np.ones((1, 1, 2, 1), dtype=np.float32)
    logits = np.zeros_like(target)
    valid = np.ones_like(target)
    full = model.evaluate(logits, target, sample_weight=valid, verbose=0)
    # Change the ignored pixel's prediction and remove its weight. The loss
    # should still equal the cross entropy of the one remaining valid pixel.
    logits[0, 0, 1, 0] = -10.0
    valid[0, 0, 1, 0] = 0.0
    partial = model.evaluate(logits, target, sample_weight=valid, verbose=0)
    assert full[0] == pytest.approx(np.log(2), abs=1e-6)
    assert partial[0] == pytest.approx(np.log(2), abs=1e-6)


def test_training_rejects_runtime_without_valid_pixel_loss_reduction() -> None:
    import pytest
    from types import SimpleNamespace
    from hydroshield.pipelines.train_tensorflow_mvp import _compile_model

    def unsupported_loss(**kwargs):
        raise ValueError("unsupported reduction")

    keras = SimpleNamespace(
        optimizers=SimpleNamespace(Adam=lambda **kwargs: None),
        losses=SimpleNamespace(BinaryCrossentropy=unsupported_loss),
    )
    settings = TensorFlowTrainSettings.from_yaml(
        Path("configs/tensorflow_nvidia_train.yaml"), "overfit"
    )
    with pytest.raises(RuntimeError, match="mean_with_sample_weight"):
        _compile_model(SimpleNamespace(keras=keras), None, settings, 0.001)


def test_all_ignored_sample_is_rejected_after_preprocessing(monkeypatch) -> None:
    import numpy as np
    import pandas as pd
    import pytest
    from types import SimpleNamespace
    from hydroshield.pipelines import train_tensorflow_mvp as training

    settings = TensorFlowTrainSettings.from_yaml(
        Path("configs/tensorflow_nvidia_train.yaml"), "overfit"
    )
    image = np.random.default_rng(1).integers(0, 256, size=(4, 4, 3), dtype=np.uint8)
    monkeypatch.setattr(training.cv2, "imread", lambda path: image)
    monkeypatch.setattr(training, "load_binary_mask", lambda path, mapping: np.full((4, 4), 255, dtype=np.uint8))
    row = pd.Series({"sample_id": "void", "dataset": "example", "file_path": "x", "mask_path": "y"})
    with pytest.raises(ValueError, match="no valid pixels"):
        training._load_pair(row, Path("manifest.csv"), SimpleNamespace(mask_mappings={"example": None}), settings, augment=False, seed=1)
