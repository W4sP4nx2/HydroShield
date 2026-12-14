from __future__ import annotations

import argparse
import hashlib
import inspect
import json
import random
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator

import cv2
import numpy as np
import pandas as pd
import yaml

from backend.app.vision.preprocess import (
    AugmentationConfig,
    PreprocessConfig,
    augment_training_pair,
    bgr_to_rgb,
    letterbox_mask,
    preprocess_rgb_image,
)
from hydroshield.data_contract import DataContract
from hydroshield.manifest import audit_manifest, load_binary_mask, read_manifest


@dataclass(frozen=True)
class TensorFlowTrainSettings:
    image_size: int
    batch_size: int
    epochs: int
    learning_rate: float
    seed: int
    require_nvidia_gpu: bool
    mixed_precision: bool
    deterministic_ops: bool
    jit_compile: bool
    encoder_weights: str | None
    encoder_alpha: float
    frozen_encoder_epochs: int
    unfreeze_last_layers: int
    fine_tune_learning_rate: float
    gradient_accumulation_steps: int
    overfit_samples: int | None
    overfit_target_water_iou: float | None
    possible_overfit_relative_gap: float
    minimum_relative_train_loss_reduction: float
    augmentation: AugmentationConfig

    @classmethod
    def from_yaml(cls, path: Path, mode: str) -> "TensorFlowTrainSettings":
        payload = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
        if mode not in {"smoke", "overfit", "train"}:
            raise ValueError(f"unsupported TensorFlow mode: {mode}")
        section_name = {
            "smoke": "smoke_test",
            "overfit": "overfit_gate",
            "train": "warm_training",
        }[mode]
        runtime = payload["runtime"]
        training = payload["training"]
        section = payload[section_name]
        model = payload["model"]
        diagnostic = payload["diagnostics"]
        augmentation = payload["augmentation"]
        return cls(
            image_size=int(training["image_size"]),
            batch_size=int(section["batch_size"]),
            epochs=int(section["epochs"]),
            learning_rate=float(section["learning_rate"]),
            seed=int(training["seed"]),
            require_nvidia_gpu=bool(runtime["require_nvidia_gpu"]),
            mixed_precision=bool(runtime["mixed_precision"]),
            deterministic_ops=bool(runtime["deterministic_ops"]),
            jit_compile=bool(runtime["jit_compile"]),
            encoder_weights=(
                str(model["encoder_weights"])
                if model.get("encoder_weights") is not None
                else None
            ),
            encoder_alpha=float(model["encoder_alpha"]),
            frozen_encoder_epochs=int(section["frozen_encoder_epochs"]),
            unfreeze_last_layers=int(section["unfreeze_last_layers"]),
            fine_tune_learning_rate=float(section["fine_tune_learning_rate"]),
            gradient_accumulation_steps=int(
                section["gradient_accumulation_steps"]
            ),
            overfit_samples=(
                int(section["sample_count"]) if mode == "overfit" else None
            ),
            overfit_target_water_iou=(
                float(section["target_water_iou"]) if mode == "overfit" else None
            ),
            possible_overfit_relative_gap=float(
                diagnostic["possible_overfit_relative_gap"]
            ),
            minimum_relative_train_loss_reduction=float(
                diagnostic["minimum_relative_train_loss_reduction"]
            ),
            augmentation=AugmentationConfig(
                horizontal_flip_probability=float(
                    augmentation["horizontal_flip_probability"]
                ),
                brightness=float(augmentation["brightness"]),
                contrast=float(augmentation["contrast"]),
                gaussian_noise_std=float(augmentation["gaussian_noise_std"]),
                sun_glint_probability=float(
                    augmentation["sun_glint_probability"]
                ),
                shadow_probability=float(augmentation["shadow_probability"]),
            ),
        )


def learning_curve_diagnostics(
    history: dict[str, list[float]],
    *,
    possible_overfit_relative_gap: float,
    minimum_relative_train_loss_reduction: float,
) -> dict[str, Any]:
    losses = [float(value) for value in history.get("loss", [])]
    validation_losses = [float(value) for value in history.get("val_loss", [])]
    if not losses:
        raise ValueError("training history contains no loss values")
    best_epoch = None
    final_gap = None
    possible_overfit = False
    loss_scale = max(abs(losses[0]), 1e-12)
    relative_train_loss_reduction = (losses[0] - losses[-1]) / loss_scale
    possible_underfit = bool(
        relative_train_loss_reduction < minimum_relative_train_loss_reduction
    )
    if validation_losses:
        if len(validation_losses) != len(losses):
            raise ValueError("training and validation histories have different lengths")
        best_index = int(np.argmin(validation_losses))
        best_epoch = best_index + 1
        final_gap = validation_losses[-1] - losses[-1]
        best_value = validation_losses[best_index]
        scale = max(abs(best_value), 1e-12)
        possible_overfit = bool(
            validation_losses[-1] > best_value
            and (validation_losses[-1] - best_value) / scale
            >= possible_overfit_relative_gap
        )
    return {
        "epochs_recorded": len(losses),
        "initial_train_loss": losses[0],
        "final_train_loss": losses[-1],
        "relative_train_loss_reduction": relative_train_loss_reduction,
        "best_validation_epoch": best_epoch,
        "final_validation_loss": (
            validation_losses[-1] if validation_losses else None
        ),
        "final_generalization_gap": final_gap,
        "possible_overfit": possible_overfit,
        "possible_underfit": possible_underfit,
        "interpretation": "diagnostic_only_not_a_release_decision",
    }


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1_048_576), b""):
            digest.update(block)
    return digest.hexdigest()


def _require_tensorflow(settings: TensorFlowTrainSettings) -> tuple[Any, dict[str, Any]]:
    try:
        import tensorflow as tf
    except ImportError as exc:
        raise RuntimeError(
            "TensorFlow is not installed. Use an approved Linux NVIDIA runtime "
            "with the optional tensorflow dependency."
        ) from exc
    gpus = tf.config.list_physical_devices("GPU")
    if settings.require_nvidia_gpu and not gpus:
        raise RuntimeError("No TensorFlow GPU is visible; select an NVIDIA GPU runtime")
    for gpu in gpus:
        try:
            tf.config.experimental.set_memory_growth(gpu, True)
        except RuntimeError:
            pass
    if settings.deterministic_ops:
        tf.config.experimental.enable_op_determinism()
    policy = "mixed_float16" if settings.mixed_precision else "float32"
    tf.keras.mixed_precision.set_global_policy(policy)
    build_info = tf.sysconfig.get_build_info()
    receipt = {
        "tensorflow": tf.__version__,
        "physical_gpu_count": len(gpus),
        "gpu_names": [gpu.name for gpu in gpus],
        "cuda_build": build_info.get("is_cuda_build"),
        "cuda_version": build_info.get("cuda_version"),
        "cudnn_version": build_info.get("cudnn_version"),
        "mixed_precision_policy": policy,
        "deterministic_ops": settings.deterministic_ops,
    }
    return tf, receipt


def _resolve(manifest_path: Path, value: str) -> Path:
    path = Path(str(value))
    return path if path.is_absolute() else manifest_path.parent / path


def _load_pair(
    row: pd.Series,
    manifest_path: Path,
    contract: DataContract,
    settings: TensorFlowTrainSettings,
    *,
    augment: bool,
    seed: int,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    image_bgr = cv2.imread(str(_resolve(manifest_path, str(row["file_path"]))))
    if image_bgr is None:
        raise ValueError(f"cannot decode image for sample {row['sample_id']}")
    mapping = contract.mask_mappings[str(row["dataset"])]
    mask = load_binary_mask(_resolve(manifest_path, str(row["mask_path"])), mapping)
    image_rgb = bgr_to_rgb(image_bgr)
    if augment:
        image_rgb, mask = augment_training_pair(
            image_rgb,
            mask,
            settings.augmentation,
            np.random.default_rng(seed),
        )
    prepared = preprocess_rgb_image(
        image_rgb,
        PreprocessConfig(image_size=settings.image_size),
    )
    resized_mask = letterbox_mask(mask, prepared.transform)
    image_hwc = np.transpose(prepared.tensor[0], (1, 2, 0)).astype(np.float32)
    valid = resized_mask != 255
    if not valid.any():
        raise ValueError(f"sample {row['sample_id']} has no valid pixels after preprocessing")
    target = np.where(valid, resized_mask, 0).astype(np.float32)[..., None]
    weight = valid.astype(np.float32)[..., None]
    return image_hwc, target, weight


def _dataset(
    tf: Any,
    frame: pd.DataFrame,
    manifest_path: Path,
    contract: DataContract,
    settings: TensorFlowTrainSettings,
    *,
    augment: bool,
    shuffle: bool,
) -> Any:
    rows = [row for _, row in frame.reset_index(drop=True).iterrows()]

    def generator() -> Iterator[tuple[np.ndarray, np.ndarray, np.ndarray]]:
        for index in range(len(rows)):
            yield _load_pair(
                rows[int(index)],
                manifest_path,
                contract,
                settings,
                augment=augment,
                seed=settings.seed + index,
            )

    size = settings.image_size
    signature = (
        tf.TensorSpec((size, size, 3), tf.float32),
        tf.TensorSpec((size, size, 1), tf.float32),
        tf.TensorSpec((size, size, 1), tf.float32),
    )
    dataset = tf.data.Dataset.from_generator(generator, output_signature=signature)
    if shuffle:
        dataset = dataset.shuffle(
            max(len(rows), settings.batch_size),
            seed=settings.seed,
            reshuffle_each_iteration=True,
        )
    return dataset.batch(settings.batch_size, drop_remainder=False).prefetch(
        tf.data.AUTOTUNE
    )


def _conv_block(tf: Any, values: Any, filters: int) -> Any:
    values = tf.keras.layers.Conv2D(filters, 3, padding="same", activation="relu")(
        values
    )
    return tf.keras.layers.Conv2D(
        filters, 3, padding="same", activation="relu"
    )(values)


def build_mobilenet_v2_unet(
    tf: Any,
    image_size: int,
    *,
    encoder_weights: str | None,
    encoder_alpha: float,
) -> Any:
    inputs = tf.keras.Input((image_size, image_size, 3), name="image")
    mean = tf.constant([0.485, 0.456, 0.406], dtype=tf.float32)
    std = tf.constant([0.229, 0.224, 0.225], dtype=tf.float32)
    mobilenet_input = tf.keras.layers.Lambda(
        lambda values: ((tf.cast(values, tf.float32) * std + mean) * 2.0) - 1.0,
        name="imagenet_normalized_to_mobilenet",
    )(inputs)
    base = tf.keras.applications.MobileNetV2(
        input_tensor=mobilenet_input,
        include_top=False,
        weights=encoder_weights,
        alpha=encoder_alpha,
    )
    encoder = tf.keras.Model(
        inputs=inputs,
        outputs=[
            base.get_layer("block_1_expand_relu").output,
            base.get_layer("block_3_expand_relu").output,
            base.get_layer("block_6_expand_relu").output,
            base.get_layer("block_13_expand_relu").output,
            base.output,
        ],
        name="mobilenet_v2_encoder",
    )
    skip1, skip2, skip3, skip4, bottleneck = encoder(inputs)
    up4 = tf.keras.layers.UpSampling2D(interpolation="bilinear")(bottleneck)
    up4 = _conv_block(tf, tf.keras.layers.Concatenate()([up4, skip4]), 128)
    up3 = tf.keras.layers.UpSampling2D(interpolation="bilinear")(up4)
    up3 = _conv_block(tf, tf.keras.layers.Concatenate()([up3, skip3]), 64)
    up2 = tf.keras.layers.UpSampling2D(interpolation="bilinear")(up3)
    up2 = _conv_block(tf, tf.keras.layers.Concatenate()([up2, skip2]), 32)
    up1 = tf.keras.layers.UpSampling2D(interpolation="bilinear")(up2)
    up1 = _conv_block(tf, tf.keras.layers.Concatenate()([up1, skip1]), 16)
    full_resolution = tf.keras.layers.UpSampling2D(interpolation="bilinear")(up1)
    full_resolution = _conv_block(tf, full_resolution, 8)
    logits = tf.keras.layers.Conv2D(
        1, 1, dtype="float32", name="water_logits"
    )(full_resolution)
    return tf.keras.Model(
        inputs=inputs,
        outputs=logits,
        name="hydroshield_mobilenet_v2_unet",
    )


def _configure_encoder(model: Any, *, trainable_layers: int) -> None:
    encoder = model.get_layer("mobilenet_v2_encoder")
    encoder.trainable = trainable_layers != 0
    if trainable_layers > 0:
        for layer in encoder.layers[:-trainable_layers]:
            layer.trainable = False
        for layer in encoder.layers[-trainable_layers:]:
            layer.trainable = True


def _compile_model(tf: Any, model: Any, settings: TensorFlowTrainSettings, lr: float) -> None:
    optimizer_kwargs: dict[str, Any] = {"learning_rate": lr}
    if settings.gradient_accumulation_steps > 1:
        parameters = inspect.signature(tf.keras.optimizers.Adam).parameters
        if "gradient_accumulation_steps" not in parameters:
            raise RuntimeError(
                "This TensorFlow/Keras runtime does not support Adam gradient "
                "accumulation; reduce the batch or use the pinned optional environment"
            )
        optimizer_kwargs["gradient_accumulation_steps"] = (
            settings.gradient_accumulation_steps
        )
    try:
        loss = tf.keras.losses.BinaryCrossentropy(
            from_logits=True, reduction="mean_with_sample_weight"
        )
    except ValueError as exc:
        raise RuntimeError(
            "This Keras runtime does not support mean_with_sample_weight; "
            "use a compatible Keras/TensorFlow runtime before training. "
            "The default reduction incorrectly counts ignored pixels."
        ) from exc
    model.compile(
        optimizer=tf.keras.optimizers.Adam(**optimizer_kwargs),
        loss=loss,
        # Keras only applies per-pixel sample weights to weighted_metrics.
        # Ignore regions and letterbox padding must not enter the IoU.
        weighted_metrics=[
            tf.keras.metrics.BinaryIoU(
                target_class_ids=[1], threshold=0.0, name="water_iou", dtype="float32"
            )
        ],
        jit_compile=settings.jit_compile,
    )


def _merge_histories(histories: list[dict[str, list[float]]]) -> dict[str, list[float]]:
    merged: dict[str, list[float]] = {}
    for history in histories:
        for key, values in history.items():
            merged.setdefault(key, []).extend(float(value) for value in values)
    return merged


def run_training(
    manifest_path: Path,
    contract_path: Path,
    config_path: Path,
    output_dir: Path,
    *,
    mode: str,
    checkpoint_dir: Path | None = None,
) -> dict[str, Any]:
    settings = TensorFlowTrainSettings.from_yaml(config_path, mode)
    random.seed(settings.seed)
    np.random.seed(settings.seed)
    tf, runtime = _require_tensorflow(settings)
    tf.random.set_seed(settings.seed)
    contract = DataContract.from_yaml(contract_path)
    audit = audit_manifest(
        manifest_path, contract, check_files=True, check_duplicates=True
    )
    if not audit.ok:
        raise ValueError(f"manifest audit failed: {audit.to_dict()}")
    images = read_manifest(manifest_path).query("modality == 'image'")
    train_frame = images.query("split == 'train'")
    test_frame = images.query("split == 'test'")
    if train_frame.empty:
        raise ValueError("TensorFlow training requires a non-empty train split")
    if mode == "overfit":
        if len(train_frame) < int(settings.overfit_samples or 0):
            raise ValueError("overfit gate requires ten permitted image-mask pairs")
        train_frame = train_frame.sample(
            n=settings.overfit_samples, random_state=settings.seed
        )
        validation_frame = train_frame
    else:
        validation_frame = images.query("split == 'calibration'")
        if mode == "train" and validation_frame.empty:
            raise ValueError("warm training requires a non-empty calibration split")
        if mode == "train" and test_frame.empty:
            raise ValueError("warm training requires a non-empty untouched test split")
        if mode == "smoke":
            validation_frame = train_frame.head(settings.batch_size)
            train_frame = validation_frame
    train_data = _dataset(
        tf,
        train_frame,
        manifest_path,
        contract,
        settings,
        augment=mode == "train",
        shuffle=mode == "train",
    )
    validation_data = _dataset(
        tf,
        validation_frame,
        manifest_path,
        contract,
        settings,
        augment=False,
        shuffle=False,
    )
    test_data = (
        _dataset(
            tf,
            test_frame,
            manifest_path,
            contract,
            settings,
            augment=False,
            shuffle=False,
        )
        if mode == "train"
        else None
    )
    model = build_mobilenet_v2_unet(
        tf,
        settings.image_size,
        encoder_weights=settings.encoder_weights,
        encoder_alpha=settings.encoder_alpha,
    )
    output_dir.mkdir(parents=True, exist_ok=True)
    if mode == "smoke":
        batch = next(iter(train_data))
        logits = model(batch[0], training=False)
        report = {
            "mode": mode,
            "runtime": runtime,
            "input_shape": list(batch[0].shape),
            "logit_shape": list(logits.shape),
            "manifest_sha256": _sha256(manifest_path),
            "training_ran": False,
        }
    else:
        checkpoint_root = checkpoint_dir or output_dir / "checkpoints"
        checkpoint_root.mkdir(parents=True, exist_ok=True)
        histories: list[dict[str, list[float]]] = []

        def callbacks(phase: str, *, append: bool) -> list[Any]:
            values: list[Any] = [
                tf.keras.callbacks.TerminateOnNaN(),
                tf.keras.callbacks.CSVLogger(
                    str(output_dir / "learning_curve.csv"), append=append
                ),
                tf.keras.callbacks.ModelCheckpoint(
                    str(checkpoint_root / "best.weights.h5"),
                    monitor="val_loss",
                    save_best_only=True,
                    save_weights_only=True,
                ),
                tf.keras.callbacks.BackupAndRestore(
                    backup_dir=str(checkpoint_root / f"backup-{phase}")
                ),
            ]
            if mode == "train":
                values.append(
                    tf.keras.callbacks.EarlyStopping(
                        monitor="val_loss", patience=4, restore_best_weights=True
                    )
                )
            return values

        if settings.frozen_encoder_epochs > 0:
            _configure_encoder(model, trainable_layers=0)
            _compile_model(tf, model, settings, settings.learning_rate)
            frozen_history = model.fit(
                train_data,
                validation_data=validation_data,
                epochs=min(settings.frozen_encoder_epochs, settings.epochs),
                callbacks=callbacks("frozen", append=False),
                verbose=2,
            )
            histories.append(frozen_history.history)
        completed_epochs = sum(len(item.get("loss", [])) for item in histories)
        if completed_epochs < settings.epochs:
            _configure_encoder(
                model, trainable_layers=settings.unfreeze_last_layers
            )
            _compile_model(tf, model, settings, settings.fine_tune_learning_rate)
            fine_tune_history = model.fit(
                train_data,
                validation_data=validation_data,
                initial_epoch=completed_epochs,
                epochs=settings.epochs,
                callbacks=callbacks("fine-tune", append=completed_epochs > 0),
                verbose=2,
            )
            histories.append(fine_tune_history.history)
        history = _merge_histories(histories)
        calibration_evaluation = model.evaluate(
            validation_data, return_dict=True, verbose=0
        )
        test_evaluation = (
            model.evaluate(test_data, return_dict=True, verbose=0)
            if test_data is not None
            else None
        )
        artifact = output_dir / "candidate.keras"
        model.save(artifact)
        diagnostics = learning_curve_diagnostics(
            history,
            possible_overfit_relative_gap=settings.possible_overfit_relative_gap,
            minimum_relative_train_loss_reduction=(
                settings.minimum_relative_train_loss_reduction
            ),
        )
        water_iou = float(calibration_evaluation["water_iou"])
        report = {
            "mode": mode,
            "runtime": runtime,
            "manifest_sha256": _sha256(manifest_path),
            "training_samples": len(train_frame),
            "validation_samples": len(validation_frame),
            "test_samples": len(test_frame) if mode == "train" else 0,
            "history": {
                key: [float(value) for value in values]
                for key, values in history.items()
            },
            "learning_curve_diagnostics": diagnostics,
            "calibration_evaluation": {
                key: float(value) for key, value in calibration_evaluation.items()
            },
            "test_evaluation": (
                {key: float(value) for key, value in test_evaluation.items()}
                if test_evaluation is not None
                else None
            ),
            "overfit_target_water_iou": settings.overfit_target_water_iou,
            "overfit_gate_passed": (
                water_iou >= settings.overfit_target_water_iou
                if settings.overfit_target_water_iou is not None
                else None
            ),
            "artifact": {
                "path": artifact.name,
                "sha256": _sha256(artifact),
                "format": "keras_v3_experiment_only",
                "edge_promoted": False,
            },
            "transfer_learning": {
                "encoder": "MobileNetV2",
                "encoder_weights": settings.encoder_weights,
                "encoder_alpha": settings.encoder_alpha,
                "frozen_encoder_epochs": settings.frozen_encoder_epochs,
                "unfreeze_last_layers": settings.unfreeze_last_layers,
                "gradient_accumulation_steps": (
                    settings.gradient_accumulation_steps
                ),
                "output_name": "water_logits",
                "output_shape": [None, settings.image_size, settings.image_size, 1],
            },
            "checkpoint_dir": str(checkpoint_root),
        }
    (output_dir / "training_report.json").write_text(
        json.dumps(report, indent=2, sort_keys=True), encoding="utf-8"
    )
    return report


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run the deferred HydroShield TensorFlow NVIDIA baseline"
    )
    parser.add_argument("mode", choices=["smoke", "overfit", "train"])
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--contract", type=Path, required=True)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--checkpoint-dir", type=Path)
    args = parser.parse_args()
    report = run_training(
        args.manifest,
        args.contract,
        args.config,
        args.output_dir,
        mode=args.mode,
        checkpoint_dir=args.checkpoint_dir,
    )
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
