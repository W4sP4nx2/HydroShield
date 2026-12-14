from __future__ import annotations

import argparse
import copy
import hashlib
import json
import random
import sys
from collections.abc import Callable, Mapping
from contextlib import nullcontext
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from io import BytesIO
from math import isclose, isfinite
from pathlib import Path
from time import perf_counter
from typing import Any

import numpy as np
import pandas as pd
import torch
import torch.nn.functional as functional
import yaml
from torch import nn
from torch.utils.data import DataLoader, Dataset

from backend.app.vision.preprocess import (
    AugmentationConfig,
    PreprocessConfig,
    SensorDegradedError,
    augment_training_pair,
    bgr_to_rgb,
    decode_bgr_image,
    inspect_frame_quality,
    letterbox_mask,
    preprocess_rgb_image,
    read_bgr_image,
)
from hydroshield.data_contract import DataContract, resolve_dataset_path
from hydroshield.device import choose_device
from hydroshield.evaluation.evaluator import EvaluationAccumulator, target_boundary_summary
from hydroshield.evaluation.metrics import has_target_boundary
from hydroshield.manifest import (
    audit_manifest_frame,
    load_binary_mask,
    read_manifest,
    read_verified_manifest_file,
)
from hydroshield.pipelines.checks import (
    inspect_gradients,
    trivial_mask_baselines,
    validate_training_batch,
)
from hydroshield.pipelines.segformer_lora import LoRALinear, inject_encoder_lora, save_adapter_and_merge
from hydroshield.pipelines.training_randomness import (
    capture_random_state,
    restore_random_state,
    validate_random_state,
)
from hydroshield.reviewed_bundle import verify_reviewed_bundle
from hydroshield.run_authorization import validate_run_authorization
from hydroshield.training_artifacts import (
    TrainingArtifactManifest,
    TrainingContract,
    verify_training_artifact_manifest,
    write_training_artifact_manifest,
)

@dataclass(frozen=True)
class TrainSettings:
    checkpoint: str
    image_size: int
    batch_size: int
    epochs: int
    decoder_learning_rate: float
    encoder_learning_rate: float
    weight_decay: float
    freeze_encoder: bool
    seed: int
    num_workers: int
    boundary_tolerance: int
    augmentation: dict[str, float]
    require_cuda: bool
    mixed_precision: bool = False
    gradient_accumulation_steps: int = 1
    checkpoint_every_epochs: int = 1
    early_stopping_metric: str = "boundary_f1"
    early_stopping_patience: int | None = None
    early_stopping_min_delta: float = 0.0
    overfit_target_water_iou: float | None = None
    checkpoint_revision: str | None = None
    model_authorization_status: str = "blocked"
    evidence_tier: str = "grouped_generalization"
    claim_ceiling: str = ""
    lora_rank: int = 0
    require_tpu: bool = False
    early_stopping_min_epochs: int = 1

    def __post_init__(self) -> None:
        if type(self.lora_rank) is not int or self.lora_rank < 0 or (self.lora_rank and self.freeze_encoder):
            raise ValueError("LoRA requires a nonnegative rank and a trainable adapter path")
        if self.require_cuda and self.require_tpu:
            raise ValueError("select one accelerator profile for each run")
        if self.gradient_accumulation_steps < 1:
            raise ValueError("gradient_accumulation_steps must be positive")
        if self.checkpoint_every_epochs < 1:
            raise ValueError("checkpoint_every_epochs must be positive")
        if self.early_stopping_patience is not None and self.early_stopping_patience < 1:
            raise ValueError("early_stopping_patience must be positive when enabled")
        if self.early_stopping_min_delta < 0.0:
            raise ValueError("early_stopping_min_delta cannot be negative")
        if type(self.early_stopping_min_epochs) is not int or self.early_stopping_min_epochs < 1:
            raise ValueError("early_stopping_min_epochs must be a positive integer")
        if self.early_stopping_min_epochs > 1 and (
            self.early_stopping_patience is None or self.early_stopping_min_epochs > self.epochs
        ):
            raise ValueError("early_stopping_min_epochs requires patience and must fit within the epoch budget")
        if self.overfit_target_water_iou is not None and not (
            0.0 <= self.overfit_target_water_iou <= 1.0
        ):
            raise ValueError("target_water_iou must be between zero and one")

    @classmethod
    def from_yaml(cls, path: Path, section: str) -> "TrainSettings":
        payload = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        common = payload.get("training", {})
        selected = payload.get(section, {})
        if "early_stopping_min_epochs" in common or (
            section != "warm_training" and "early_stopping_min_epochs" in selected
        ):
            raise ValueError("early_stopping_min_epochs must be set under warm_training")
        merged = {**common, **selected}
        runtime = payload.get("runtime", {})
        authorization = payload.get("model_authorization", {})
        experiment = payload.get("experiment", {})
        return cls(
            checkpoint=str(merged["checkpoint"]),
            image_size=int(merged.get("image_size", 512)),
            batch_size=int(merged.get("batch_size", 2)),
            epochs=int(merged.get("epochs", 10)),
            decoder_learning_rate=float(merged.get("decoder_learning_rate", 1e-4)),
            encoder_learning_rate=float(merged.get("encoder_learning_rate", 1e-5)),
            weight_decay=float(merged.get("weight_decay", 1e-2)),
            freeze_encoder=bool(merged.get("freeze_encoder", False)),
            seed=int(merged.get("seed", 20261126)),
            num_workers=int(merged.get("num_workers", 2)),
            boundary_tolerance=int(merged.get("boundary_tolerance", 3)),
            augmentation={
                str(key): float(value)
                for key, value in payload.get("augmentation", {}).items()
            },
            require_cuda=bool(runtime.get("require_cuda", True)),
            require_tpu=bool(runtime.get("require_tpu", False)),
            lora_rank=merged.get("lora_rank", 0) if section != "smoke_test" else 0,
            mixed_precision=bool(merged.get("mixed_precision", False)),
            gradient_accumulation_steps=int(
                merged.get("gradient_accumulation_steps", 1)
            ),
            checkpoint_every_epochs=int(merged.get("checkpoint_every_epochs", 1)),
            early_stopping_metric=str(
                merged.get("early_stopping_metric", "boundary_f1")
            ),
            early_stopping_patience=(
                int(merged["early_stopping_patience"])
                if merged.get("early_stopping_patience") is not None
                else None
            ),
            early_stopping_min_delta=float(
                merged.get("early_stopping_min_delta", 0.0)
            ),
            early_stopping_min_epochs=selected.get("early_stopping_min_epochs", 1),
            overfit_target_water_iou=(
                float(merged["target_water_iou"])
                if "target_water_iou" in merged
                else None
            ),
            checkpoint_revision=(
                str(
                    authorization.get("approved_revision")
                    or authorization["candidate_revision"]
                )
                if authorization.get("approved_revision")
                or authorization.get("candidate_revision")
                else None
            ),
            model_authorization_status=str(
                authorization.get("status", "blocked")
            ),
            evidence_tier=str(
                experiment.get("evidence_tier", "grouped_generalization")
            ),
            claim_ceiling=str(experiment.get("claim_ceiling", "")),
        )


class ManifestSegmentationDataset(Dataset[dict[str, Any]]):
    def __init__(
        self,
        frame: pd.DataFrame,
        manifest_path: Path,
        contract: DataContract,
        *,
        image_size: int,
        augment: bool,
        augmentation: dict[str, float] | None = None,
        seed: int = 0,
        verify_sample_hashes: bool = False,
    ) -> None:
        self.verify_sample_hashes = verify_sample_hashes
        self.frame = frame.reset_index(drop=True)
        self.manifest_path = manifest_path
        self.contract = contract
        self.image_size = image_size
        self.augment = augment
        self.seed = seed
        values = augmentation or {}
        self.preprocess_config = PreprocessConfig(image_size=image_size)
        self.augmentation_config = AugmentationConfig(
            horizontal_flip_probability=values.get(
                "horizontal_flip_probability", 0.0
            ),
            brightness=values.get("brightness", 0.0),
            contrast=values.get("contrast", 0.0),
            gaussian_noise_std=values.get("gaussian_noise_std", 0.0),
            sun_glint_probability=values.get("sun_glint_probability", 0.0),
            shadow_probability=values.get("shadow_probability", 0.0),
        )
        if augment and "split" in self.frame.columns:
            unexpected = set(self.frame["split"].astype(str)) - {"train"}
            if unexpected:
                raise ValueError(
                    "augmentation is allowed only for training rows; "
                    f"received splits {sorted(unexpected)}"
                )

    def __len__(self) -> int:
        return len(self.frame)

    def __getitem__(self, index: int) -> dict[str, Any]:
        row = self.frame.iloc[index]
        image_path = resolve_dataset_path(row["file_path"], self.manifest_path)
        mask_path = resolve_dataset_path(row["mask_path"], self.manifest_path)
        mapping = self.contract.mask_mappings[str(row["dataset"])]
        if self.verify_sample_hashes:
            image_bgr = decode_bgr_image(read_verified_manifest_file(image_path, row["content_sha256"]))
            mask_source = BytesIO(read_verified_manifest_file(mask_path, row["mask_sha256"]))
        else:
            image_bgr = read_bgr_image(image_path)
            mask_source = mask_path
        image_rgb = bgr_to_rgb(image_bgr)
        quality = inspect_frame_quality(image_rgb, self.preprocess_config)
        if quality.degraded:
            raise SensorDegradedError(
                f"training sample {row['sample_id']!r}: "
                + "; ".join(quality.degraded_reasons),
                quality,
            )
        binary_mask = load_binary_mask(mask_source, mapping)
        if self.augment:
            generator_seed = (
                int(torch.initial_seed()) + self.seed + int(index)
            ) % (2**32)
            image_rgb, binary_mask = augment_training_pair(
                image_rgb,
                binary_mask,
                self.augmentation_config,
                np.random.default_rng(generator_seed),
            )
        prepared = preprocess_rgb_image(
            image_rgb,
            self.preprocess_config,
            reject_degraded=False,
        )
        resized_mask = letterbox_mask(
            binary_mask,
            prepared.transform,
            ignore_value=self.preprocess_config.mask_ignore_value,
        )
        pixel_values = torch.from_numpy(prepared.tensor[0].copy())
        labels = torch.from_numpy(resized_mask.astype(np.int64, copy=False))
        return {
            "pixel_values": pixel_values,
            "labels": labels,
            "sample_id": str(row["sample_id"]),
        }


def build_binary_model(checkpoint: str, revision: str | None = None) -> nn.Module:
    try:
        from transformers import AutoModelForSemanticSegmentation
    except ImportError as exc:
        raise RuntimeError("transformers is required for SegFormer training") from exc
    return AutoModelForSemanticSegmentation.from_pretrained(
        checkpoint,
        num_labels=2,
        id2label={0: "background", 1: "water"},
        label2id={"background": 0, "water": 1},
        ignore_mismatched_sizes=True,
        revision=revision,
    )


def validate_model_authorization(settings: TrainSettings) -> str:
    if (
        settings.model_authorization_status
        not in {"approved", "external_receipt_required"}
        or settings.checkpoint_revision is None
    ):
        raise RuntimeError(
            "training requires an exact pinned model checkpoint revision"
        )
    return f"{settings.checkpoint}@{settings.checkpoint_revision}"


def validate_evidence_tier(frame: pd.DataFrame, settings: TrainSettings) -> bool:
    rationales = set(frame["split_rationale"].astype(str))
    exploratory_marker = "exploratory_similarity_guard_not_capture_independent"
    if settings.evidence_tier == "exploratory_learnability":
        if rationales != {exploratory_marker}:
            raise ValueError(
                "exploratory learning requires the explicit non-independent "
                "split rationale on every image"
            )
        return False
    if settings.evidence_tier == "grouped_generalization":
        if exploratory_marker in rationales:
            raise ValueError(
                "an exploratory similarity split cannot support grouped generalization"
            )
        return True
    raise ValueError(f"unsupported evidence tier: {settings.evidence_tier!r}")


def combined_loss(logits: torch.Tensor, labels: torch.Tensor) -> torch.Tensor:
    if logits.shape[-2:] != labels.shape[-2:]:
        logits = functional.interpolate(
            logits, size=labels.shape[-2:], mode="bilinear", align_corners=False
        )
    valid = labels != 255
    if not torch.any(valid):
        raise ValueError("cannot compute loss for a batch with no valid pixels")
    cross_entropy = functional.cross_entropy(logits, labels, ignore_index=255)
    water_probability = torch.softmax(logits, dim=1)[:, 1]
    target = (labels == 1).float()
    probability = water_probability[valid]
    target = target[valid]
    smooth = 1e-6
    dice_loss = 1.0 - (
        2.0 * torch.sum(probability * target) + smooth
    ) / (torch.sum(probability) + torch.sum(target) + smooth)
    return cross_entropy + dice_loss


def _encoder_module(model: nn.Module) -> nn.Module:
    segformer = getattr(model, "segformer", None)
    candidates = (
        getattr(segformer, "encoder", None),
        segformer if isinstance(getattr(segformer, "stages", None), nn.Module) else None,
        getattr(getattr(model, "model", None), "encoder", None),
        getattr(getattr(model, "base_model", None), "encoder", None),
    )
    encoder = next(
        (candidate for candidate in candidates if isinstance(candidate, nn.Module)),
        None,
    )
    if encoder is None:
        raise ValueError(
            "checkpoint does not expose a supported SegFormer encoder path "
            "(segformer.encoder, Transformers 5 segformer.stages, "
            "model.encoder or base_model.encoder)"
        )
    return encoder


def configure_optimizer(model: nn.Module, settings: TrainSettings) -> torch.optim.Optimizer:
    encoder = _encoder_module(model)
    if settings.lora_rank:
        inject_encoder_lora(encoder, settings.lora_rank)
    else:
        encoder.requires_grad_(not settings.freeze_encoder)
    encoder_ids = {id(parameter) for parameter in encoder.parameters()}
    encoder_parameters = []
    decoder_parameters = []
    for parameter in model.parameters():
        if parameter.requires_grad:
            group = encoder_parameters if id(parameter) in encoder_ids else decoder_parameters
            group.append(parameter)
    groups: list[dict[str, Any]] = [
        {"params": decoder_parameters, "lr": settings.decoder_learning_rate}
    ]
    if encoder_parameters:
        groups.append({"params": encoder_parameters, "lr": settings.encoder_learning_rate})
    return torch.optim.AdamW(groups, weight_decay=settings.weight_decay)


def _forward_logits(model: nn.Module, pixel_values: torch.Tensor) -> torch.Tensor:
    outputs = model(pixel_values=pixel_values)
    return outputs.logits


def train_epoch(
    model: nn.Module,
    loader: DataLoader[dict[str, Any]],
    optimizer: torch.optim.Optimizer,
    device: torch.device,
    *,
    mixed_precision: bool = False,
    gradient_accumulation_steps: int = 1,
    scaler: torch.amp.GradScaler | None = None,
) -> tuple[float, dict[str, Any]]:
    if gradient_accumulation_steps < 1:
        raise ValueError("gradient_accumulation_steps must be positive")
    model.train()
    losses: list[float] = []
    last_gradient: dict[str, Any] | None = None
    amp_enabled = mixed_precision and device.type == "cuda"
    scaler = scaler or torch.amp.GradScaler("cuda", enabled=amp_enabled)
    optimizer.zero_grad(set_to_none=True)
    total_batches = len(loader)
    for step, batch in enumerate(loader):
        window_start = step - step % gradient_accumulation_steps
        window_batches = min(gradient_accumulation_steps, total_batches - window_start)
        validate_training_batch(batch["pixel_values"], batch["labels"])
        pixel_values = batch["pixel_values"].to(device)
        labels = batch["labels"].to(device)
        precision = torch.autocast(device_type="cuda", dtype=torch.float16) if amp_enabled else nullcontext()
        with precision:
            loss = combined_loss(_forward_logits(model, pixel_values), labels)
            accumulated_loss = loss / window_batches
        scaler.scale(accumulated_loss).backward()
        if step + 1 == window_start + window_batches:
            scaler.unscale_(optimizer)
            gradient = inspect_gradients(model)
            if not gradient.finite or not gradient.nonzero:
                raise RuntimeError(f"invalid gradients: {gradient.to_dict()}")
            scaler.step(optimizer)
            scaler.update()
            optimizer.zero_grad(set_to_none=True)
            last_gradient = gradient.to_dict()
        losses.append(float(loss.detach().cpu().item()))
    if not losses or last_gradient is None:
        raise ValueError("training loader produced no batches")
    return float(np.mean(losses)), last_gradient


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1_048_576), b""):
            digest.update(block)
    return digest.hexdigest()


def write_failure_report(
    output_dir: Path,
    *,
    mode: str,
    error: Exception,
    manifest_path: Path | None = None,
    config_path: Path | None = None,
) -> Path:
    """Persist a bounded failure receipt without hiding the original exception."""
    output_dir.mkdir(parents=True, exist_ok=True)
    payload: dict[str, Any] = {
        "schema_version": 1,
        "status": "failed",
        "mode": mode,
        "recorded_at": datetime.now(UTC).isoformat(),
        "error_type": type(error).__name__,
        "message": str(error),
    }
    for name, path in (("manifest", manifest_path), ("config", config_path)):
        if path is not None and path.is_file():
            payload[f"{name}_sha256"] = _sha256(path)
    target = output_dir / "failure_report.json"
    target.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return target


def _argument_path(argv: list[str], flag: str) -> Path | None:
    try:
        return Path(argv[argv.index(flag) + 1])
    except (ValueError, IndexError):
        return None


def write_cli_failure_report(error: Exception, argv: list[str]) -> Path | None:
    output_dir = _argument_path(argv, "--output-dir")
    if output_dir is None:
        return None
    mode = argv[0] if argv else "unknown"
    return write_failure_report(
        output_dir,
        mode=mode,
        error=error,
        manifest_path=_argument_path(argv, "--manifest"),
        config_path=_argument_path(argv, "--config"),
    )


def _checkpoint_path(checkpoint_dir: Path) -> Path:
    return checkpoint_dir / "latest.pt"


def _settings_fingerprint(
    settings: TrainSettings,
    data_contract_sha256: str,
    overfit_bindings: Mapping[str, str] | None = None,
) -> str:
    options = asdict(settings)
    for field in ("lora_rank", "require_tpu"):
        if not options[field]:
            del options[field]
    # At the default, patience has always been eligible from the first epoch.
    if settings.early_stopping_min_epochs == 1:
        del options["early_stopping_min_epochs"]
    identity = {"settings": options, "data_contract_sha256": data_contract_sha256}
    if overfit_bindings:
        identity["overfit_evidence"] = dict(overfit_bindings)
    if settings.gradient_accumulation_steps > 1:
        # Keep checkpoints from the older normalization out of resumed runs.
        identity["gradient_accumulation_policy"] = "mean_over_actual_window"
    payload = json.dumps(identity, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _save_checkpoint(
    checkpoint_dir: Path,
    *,
    model: nn.Module,
    optimizer: torch.optim.Optimizer,
    scaler: torch.amp.GradScaler,
    epoch: int,
    history: list[dict[str, Any]],
    manifest_sha256: str,
    checkpoint_id: str,
    settings_fingerprint: str,
    selection_state: dict[str, Any] | None = None,
    loader_generators: Mapping[str, torch.Generator] | None = None,
) -> Path:
    checkpoint_dir.mkdir(parents=True, exist_ok=True)
    target = _checkpoint_path(checkpoint_dir)
    temporary = checkpoint_dir / ".latest.pt.tmp"
    torch.save(
        {
            "schema_version": 2,
            "epoch": epoch,
            "model": model.state_dict(),
            "optimizer": optimizer.state_dict(),
            "scaler": scaler.state_dict(),
            "history": history,
            "manifest_sha256": manifest_sha256,
            "checkpoint_id": checkpoint_id,
            "settings_fingerprint": settings_fingerprint,
            "selection_state": selection_state,
            "random_state": capture_random_state(
                next(model.parameters()).device, loader_generators or {}
            ),
        },
        temporary,
    )
    temporary.replace(target)
    return target


def _resume_checkpoint(
    checkpoint_dir: Path,
    *,
    model: nn.Module,
    optimizer: torch.optim.Optimizer,
    scaler: torch.amp.GradScaler,
    manifest_sha256: str,
    checkpoint_id: str,
    settings_fingerprint: str,
    device: torch.device,
    loader_generators: Mapping[str, torch.Generator] | None = None,
) -> tuple[int, list[dict[str, Any]], dict[str, Any] | None]:
    path = _checkpoint_path(checkpoint_dir)
    if not path.is_file():
        raise FileNotFoundError(f"resume checkpoint does not exist: {path}")
    payload = torch.load(path, map_location="cpu", weights_only=True)
    if payload.get("manifest_sha256") != manifest_sha256:
        raise ValueError("resume checkpoint belongs to a different manifest")
    if payload.get("checkpoint_id") != checkpoint_id:
        raise ValueError("resume checkpoint belongs to a different base checkpoint")
    if payload.get("settings_fingerprint") != settings_fingerprint:
        raise ValueError("resume checkpoint belongs to different training settings or data contract")
    randomness = payload.get("random_state")
    if payload.get("schema_version") != 2 or not isinstance(randomness, dict):
        raise ValueError(
            "checkpoint has no resumable random state; start a fresh run instead"
        )
    validate_random_state(randomness, device, loader_generators or {})
    model.load_state_dict(payload["model"])
    optimizer.load_state_dict(payload["optimizer"])
    scaler.load_state_dict(payload.get("scaler", {}))
    restore_random_state(randomness, device, loader_generators or {})
    return (
        int(payload["epoch"]),
        list(payload.get("history", [])),
        copy.deepcopy(payload.get("selection_state")),
    )


def _cpu_model_state(model: nn.Module) -> dict[str, torch.Tensor]:
    return {
        name: value.detach().cpu().clone()
        for name, value in model.state_dict().items()
    }


def update_early_stopping(
    state: dict[str, Any],
    *,
    metric: float | None,
    epoch: int,
    model: nn.Module,
    min_delta: float,
    patience: int,
    min_epochs: int = 1,
) -> tuple[bool, bool]:
    if metric is None or not np.isfinite(metric):
        raise RuntimeError(f"early-stopping metric is missing or non-finite: {metric!r}")
    metric = float(metric)
    best_metric = state.get("best_metric")
    improved = best_metric is None or metric > float(best_metric) + min_delta
    if improved:
        state.update(
            {
                "best_metric": metric,
                "best_epoch": epoch,
                "epochs_without_improvement": 0,
                "best_model_state": _cpu_model_state(model),
            }
        )
    else:
        state["epochs_without_improvement"] = (
            int(state.get("epochs_without_improvement", 0)) + 1
        )
    should_stop = epoch >= min_epochs and int(state["epochs_without_improvement"]) >= patience
    state["stopped_early"] = should_stop
    return improved, should_stop


def evaluate_model(
    model: nn.Module,
    loader: DataLoader[dict[str, Any]],
    device: torch.device,
    *,
    boundary_tolerance: int,
) -> dict[str, Any]:
    model.eval()
    accumulator = EvaluationAccumulator(boundary_tolerance=boundary_tolerance)
    with torch.inference_mode():
        for batch in loader:
            pixel_values = batch["pixel_values"].to(device)
            labels = batch["labels"]
            logits = _forward_logits(model, pixel_values)
            logits = functional.interpolate(
                logits, size=labels.shape[-2:], mode="bilinear", align_corners=False
            )
            probability = torch.softmax(logits, dim=1)[:, 1].cpu().numpy()
            prediction = (probability >= 0.5).astype(np.uint8)
            for index, sample_id in enumerate(batch["sample_id"]):
                accumulator.add(
                    str(sample_id),
                    labels[index].numpy(),
                    prediction[index],
                    water_probability=probability[index],
                )
    return accumulator.to_dict()


def _check_calibration_boundary(
    evaluation: dict[str, Any], expected_sample_ids: list[str]
) -> dict[str, Any]:
    result = target_boundary_summary(evaluation["samples"])
    if result["sample_ids"] != expected_sample_ids:
        raise ValueError("scored reference boundary samples changed during calibration")
    return result


def _make_loader(
    frame: pd.DataFrame,
    manifest_path: Path,
    contract: DataContract,
    settings: TrainSettings,
    *,
    augment: bool,
    shuffle: bool,
    verify_sample_hashes: bool = False,
) -> DataLoader[dict[str, Any]]:
    dataset = ManifestSegmentationDataset(
        frame,
        manifest_path,
        contract,
        image_size=settings.image_size,
        augment=augment,
        augmentation=settings.augmentation,
        seed=settings.seed,
        verify_sample_hashes=verify_sample_hashes,
    )
    generator = torch.Generator()
    generator.manual_seed(settings.seed)
    return DataLoader(
        dataset,
        batch_size=settings.batch_size,
        shuffle=shuffle,
        num_workers=settings.num_workers,
        pin_memory=torch.cuda.is_available(),
        generator=generator,
    )


def select_overfit_samples(
    train_frame: pd.DataFrame,
    *,
    sample_count: int,
    seed: int,
) -> pd.DataFrame:
    """Freeze a small overfit set without repeating a similarity/capture group."""
    if sample_count <= 0:
        raise ValueError("overfit sample count must be positive")
    if len(train_frame) < sample_count:
        raise ValueError(
            f"overfit gate requires at least {sample_count} training images"
        )
    if "group_id" not in train_frame.columns:
        raise ValueError("overfit gate requires manifest group_id authority")
    group_ids = train_frame["group_id"].fillna("").astype(str).str.strip()
    if group_ids.eq("").any():
        missing = train_frame.loc[group_ids.eq(""), "sample_id"].astype(str).tolist()
        raise ValueError(f"overfit samples have missing group_id: {missing}")
    draws = train_frame.assign(group_id=group_ids).sample(frac=1, random_state=seed)
    representatives = draws.drop_duplicates(subset="group_id")
    if len(representatives) < sample_count:
        raise ValueError(
            f"overfit gate requires {sample_count} group-distinct samples; "
            f"found {len(representatives)} groups"
        )
    return representatives.iloc[:sample_count].copy()


def run_training(
    manifest_path: Path,
    contract_path: Path,
    settings: TrainSettings,
    *,
    device_name: str,
    overfit_samples: int | None = None,
    device_override: torch.device | None = None,
    checkpoint_dir: Path | None = None,
    resume: bool = False,
    authorization_path: Path | None = None,
    overfit_report_path: Path | None = None,
    training_config_path: Path | None = None,
) -> tuple[nn.Module, dict[str, Any]]:
    if overfit_samples is not None and settings.early_stopping_min_epochs != 1:
        raise ValueError("early_stopping_min_epochs applies only to warm training")
    random.seed(settings.seed)
    np.random.seed(settings.seed)
    torch.manual_seed(settings.seed)
    data_contract_sha256 = _sha256(contract_path)
    contract = DataContract.from_yaml(contract_path)
    manifest_bytes = manifest_path.read_bytes()
    manifest_sha256 = hashlib.sha256(manifest_bytes).hexdigest()
    frame = read_manifest(BytesIO(manifest_bytes))
    asset_splits = {"train", "calibration"} if overfit_samples is None else {"train"}
    audit = audit_manifest_frame(
        frame,
        manifest_path,
        contract,
        check_duplicates=True,
        asset_splits=asset_splits,
    )
    if not audit.ok:
        raise ValueError(f"manifest audit failed: {audit.to_dict()}")
    images = frame[frame["modality"].eq("image")]
    generalization_claim_allowed = validate_evidence_tier(images, settings)
    checkpoint_identity = validate_model_authorization(settings)
    if authorization_path is None:
        raise RuntimeError("overfit and warm training require --authorization")
    authority_columns = {
        field: set(images[field].astype(str))
        for field in ("dataset", "source_revision", "license_id")
    }
    ambiguous = {
        field: sorted(values)
        for field, values in authority_columns.items()
        if len(values) != 1
    }
    if ambiguous:
        raise ValueError(
            f"training manifest has ambiguous authorization fields: {ambiguous}"
        )
    authorization = validate_run_authorization(
        authorization_path,
        checkpoint=settings.checkpoint,
        checkpoint_revision=str(settings.checkpoint_revision),
        evidence_tier=settings.evidence_tier,
        dataset=next(iter(authority_columns["dataset"])),
        dataset_revision=next(iter(authority_columns["source_revision"])),
        dataset_license=next(iter(authority_columns["license_id"])),
    )
    refreeze = None
    if authority_columns["dataset"] == {"mastr1325"}:
        if manifest_path.name != "manifest.csv":
            raise ValueError("MaSTr1325 training requires the refrozen bundle's manifest.csv")
        refreeze = verify_reviewed_bundle(manifest_path.parent)
        if manifest_sha256 != refreeze.output_manifest_sha256:
            raise ValueError("training manifest differs from the refrozen bytes")
    train_frame = images[images["split"].eq("train")]
    if train_frame.empty:
        raise ValueError("training requires a non-empty train split")
    test_frame = images[images["split"].eq("test")]
    if overfit_samples is not None:
        train_frame = select_overfit_samples(
            train_frame,
            sample_count=overfit_samples,
            seed=settings.seed,
        )
        validation_frame = train_frame
    else:
        validation_frame = images[images["split"].eq("calibration")]
        if validation_frame.empty:
            raise ValueError("warm training requires a non-empty calibration split")
        if test_frame.empty:
            raise ValueError("warm training requires a non-empty untouched test split")
    device = device_override if device_override is not None else choose_device(device_name)
    if settings.require_cuda and device.type != "cuda":
        raise RuntimeError(
            "real SegFormer training is restricted to an authorized CUDA environment; "
            "run the smoke mode for local wiring checks"
        )
    if settings.require_tpu and device.type != "tpu":
        raise RuntimeError("the TPU profile requires a registered native TorchTPU device")
    overfit_bindings: dict[str, str] = {}
    if overfit_samples is None and (refreeze is not None or overfit_report_path is not None):
        if overfit_report_path is None or training_config_path is None:
            raise ValueError("warm training requires the completed overfit report and training config")
        overfit_bindings = validate_overfit_report(
            overfit_report_path,
            manifest_sha256=manifest_sha256,
            contract_sha256=data_contract_sha256,
            config_path=training_config_path,
            authorization_path=authorization_path,
            authorization_receipt_sha256=authorization["receipt_sha256"],
            refreeze_receipt_sha256=refreeze.receipt_sha256 if refreeze is not None else None,
            warm_settings=settings,
            train_frame=train_frame,
            device_type=device.type,
        )
    if device.type == "tpu" and (resume or checkpoint_dir is not None):
        raise ValueError("TPU checkpoint/resume is unavailable because accelerator RNG state is not recorded")
    train_loader = _make_loader(
        train_frame,
        manifest_path,
        contract,
        settings,
        augment=overfit_samples is None,
        shuffle=True,
        verify_sample_hashes=True,
    )
    validation_loader = _make_loader(
        validation_frame,
        manifest_path,
        contract,
        settings,
        augment=False,
        shuffle=False,
        verify_sample_hashes=True,
    )
    loader_generators = {
        "train": train_loader.generator,
        "calibration": validation_loader.generator,
    }
    first_batch = next(iter(train_loader))
    validate_training_batch(first_batch["pixel_values"], first_batch["labels"])
    validation_labels = np.concatenate(
        [batch["labels"].numpy() for batch in validation_loader], axis=0
    )
    baselines = trivial_mask_baselines(validation_labels)
    early_stopping_enabled = (
        overfit_samples is None and settings.early_stopping_patience is not None
    )
    use_target_boundary = (
        early_stopping_enabled and settings.early_stopping_metric == "target_boundary_f1"
    )
    target_boundary_sample_ids: list[str] = []
    target_boundary_group_count = 0
    if use_target_boundary:
        supported = validation_frame.loc[
            [has_target_boundary(mask) for mask in validation_labels]
        ]
        if supported.empty:
            raise ValueError("target_boundary_f1 requires a calibration mask with a scored reference boundary")
        target_boundary_sample_ids = supported["sample_id"].astype(str).tolist()
        target_boundary_group_count = int(supported["group_id"].nunique())

    model = build_binary_model(settings.checkpoint, revision=settings.checkpoint_revision).to(device)
    optimizer = configure_optimizer(model, settings)
    amp_enabled = settings.mixed_precision and device.type == "cuda"
    scaler = torch.amp.GradScaler("cuda", enabled=amp_enabled)
    settings_fingerprint = _settings_fingerprint(settings, data_contract_sha256, overfit_bindings)
    resolved_checkpoint_dir = checkpoint_dir
    if resume and resolved_checkpoint_dir is None:
        raise ValueError("resume requires --checkpoint-dir")
    start_epoch = 0
    history: list[dict[str, Any]] = []
    selection_state: dict[str, Any] = {
        "metric": settings.early_stopping_metric,
        "best_metric": None,
        "best_epoch": None,
        "epochs_without_improvement": 0,
        "stopped_early": False,
        "best_model_state": None,
    }
    if resume and resolved_checkpoint_dir is not None:
        start_epoch, history, resumed_selection_state = _resume_checkpoint(
            resolved_checkpoint_dir,
            model=model,
            optimizer=optimizer,
            scaler=scaler,
            manifest_sha256=manifest_sha256,
            checkpoint_id=checkpoint_identity,
            settings_fingerprint=settings_fingerprint,
            device=device,
            loader_generators=loader_generators,
        )
        if resumed_selection_state is not None:
            selection_state = resumed_selection_state
    stop_epoch = start_epoch if selection_state["stopped_early"] else settings.epochs
    fit_started = perf_counter()
    for epoch in range(start_epoch, stop_epoch):
        loss, gradient = train_epoch(
            model,
            train_loader,
            optimizer,
            device,
            mixed_precision=settings.mixed_precision,
            gradient_accumulation_steps=settings.gradient_accumulation_steps,
            scaler=scaler,
        )
        evaluation = evaluate_model(
            model,
            validation_loader,
            device,
            boundary_tolerance=settings.boundary_tolerance,
        )
        selection_metric: float | None = None
        boundary_diagnostic: dict[str, int] = {}
        improved = False
        should_stop = False
        if early_stopping_enabled:
            if use_target_boundary:
                target_boundary = _check_calibration_boundary(evaluation, target_boundary_sample_ids)
                selection_metric = target_boundary["mean_boundary_f1"]
                boundary_diagnostic["predicted_without_target_samples"] = (
                    target_boundary["predicted_without_target_samples"]
                )
            else:
                summary = evaluation["summary"]
                metric_name = settings.early_stopping_metric
                raw_metric = summary["pooled"].get(
                    metric_name, summary.get("macro", {}).get(f"mean_{metric_name}")
                )
                selection_metric = float(raw_metric) if raw_metric is not None else None
            improved, should_stop = update_early_stopping(
                selection_state,
                metric=selection_metric,
                epoch=epoch + 1,
                model=model,
                min_delta=settings.early_stopping_min_delta,
                patience=int(settings.early_stopping_patience or 0),
                min_epochs=settings.early_stopping_min_epochs,
            )
        history.append(
            {
                "epoch": epoch + 1,
                "loss": loss,
                "gradient": gradient,
                "evaluation": evaluation["summary"],
                "selection_metric": selection_metric,
                "selection_improved": improved if early_stopping_enabled else None,
                **boundary_diagnostic,
            }
        )
        if resolved_checkpoint_dir is not None and (
            (epoch + 1) % settings.checkpoint_every_epochs == 0
            or epoch + 1 == settings.epochs
            or should_stop
        ):
            _save_checkpoint(
                resolved_checkpoint_dir,
                model=model,
                optimizer=optimizer,
                scaler=scaler,
                epoch=epoch + 1,
                history=history,
                manifest_sha256=manifest_sha256,
                checkpoint_id=checkpoint_identity,
                settings_fingerprint=settings_fingerprint,
                selection_state=selection_state,
                loader_generators=loader_generators,
            )
        if should_stop:
            break
    if early_stopping_enabled:
        best_model_state = selection_state.get("best_model_state")
        if not isinstance(best_model_state, dict) or not best_model_state:
            raise RuntimeError("early stopping completed without a best model state")
        model.load_state_dict(best_model_state)
    final_evaluation = evaluate_model(
        model,
        validation_loader,
        device,
        boundary_tolerance=settings.boundary_tolerance,
    )
    if use_target_boundary:
        final_evaluation["target_boundary"] = _check_calibration_boundary(
            final_evaluation, target_boundary_sample_ids
        )
    final_water_iou = final_evaluation["summary"]["pooled"]["water_iou"]
    # The test role remains sealed during baseline training and hyperparameter
    # selection. A separately locked evaluation command must consume it once.
    test_evaluation = None
    baseline_water_ious = [
        values["water_iou"]
        for values in baselines.values()
        if values["water_iou"] is not None
    ]
    beats_trivial = bool(
        final_water_iou is not None
        and baseline_water_ious
        and final_water_iou > max(baseline_water_ious)
    )
    finite_gradients = bool(history) and all(
        _finite_epoch(row, index) for index, row in enumerate(history, start=1)
    )
    overfit_gate_passed = (
        bool(
            finite_gradients
            and len(history) == settings.epochs
            and final_water_iou is not None
            and settings.overfit_target_water_iou is not None
            and final_water_iou >= settings.overfit_target_water_iou
        )
        if overfit_samples is not None
        else None
    )
    report = {
        "mode": "overfit" if overfit_samples is not None else "warm_train",
        "evidence_tier": settings.evidence_tier,
        "claim_ceiling": settings.claim_ceiling,
        "generalization_claim_allowed": generalization_claim_allowed,
        "checkpoint": settings.checkpoint,
        "checkpoint_revision": settings.checkpoint_revision,
        "lora_rank": settings.lora_rank,
        **({"lora_targets": [name for name, layer in model.named_modules() if isinstance(layer, LoRALinear)],
            "trainable_parameters": sum(parameter.numel() for parameter in model.parameters() if parameter.requires_grad)}
           if settings.lora_rank else {}),
        **(
            {"post_review_refreeze_receipt_sha256": refreeze.receipt_sha256}
            if refreeze is not None
            else {}
        ),
        "authorization_receipt_sha256": authorization["receipt_sha256"],
        "authorization_approved_at": authorization["approved_at"],
        **overfit_bindings,
        "device": str(device),
        "manifest_sha256": manifest_sha256,
        "settings_fingerprint": settings_fingerprint,
        "data_contract_sha256": data_contract_sha256,
        "training_samples": len(train_frame),
        "training_sample_ids": train_frame["sample_id"].astype(str).tolist(),
        "training_group_ids": train_frame["group_id"].astype(str).tolist(),
        "validation_samples": len(validation_frame),
        "test_samples": len(test_frame) if overfit_samples is None else 0,
        "trivial_baselines_validation": baselines,
        "history": history,
        "final_evaluation": final_evaluation,
        "test_evaluation": test_evaluation,
        "test_role_status": (
            "sealed_during_training" if overfit_samples is None else "not_applicable"
        ),
        "asset_audit_splits": sorted(asset_splits),
        "early_stopping": {
            "enabled": early_stopping_enabled,
            "metric": settings.early_stopping_metric,
            "patience": settings.early_stopping_patience,
            "min_epochs": settings.early_stopping_min_epochs,
            "min_delta": settings.early_stopping_min_delta,
            "best_metric": selection_state.get("best_metric"),
            "best_epoch": selection_state.get("best_epoch"),
            "stopped_early": bool(selection_state.get("stopped_early")),
            "epochs_completed": len(history),
            **(
                {
                    "target_boundary_sample_ids": target_boundary_sample_ids,
                    "target_boundary_group_count": target_boundary_group_count,
                }
                if use_target_boundary
                else {}
            ),
        },
        "overfit_target_water_iou": settings.overfit_target_water_iou,
        "overfit_gate_passed": overfit_gate_passed,
        "training_runtime": {
            "torch_version": str(torch.__version__),
            "fit_with_calibration_seconds_this_invocation": perf_counter() - fit_started,
            **({"gpu_name": torch.cuda.get_device_name(device)} if device.type == "cuda" else {}),
            **({"tpu_devices_visible": torch.accelerator.device_count()} if device.type == "tpu" else {}),
            "mixed_precision_requested": settings.mixed_precision,
            "mixed_precision_enabled": amp_enabled,
            "gradient_accumulation_steps": settings.gradient_accumulation_steps,
            "resumed": resume,
            "start_epoch": start_epoch,
            "checkpoint_dir": (
                str(resolved_checkpoint_dir)
                if resolved_checkpoint_dir is not None
                else None
            ),
        },
        "gate_checks": {
            "finite_nonzero_gradients": finite_gradients,
            "beats_best_trivial_water_iou": beats_trivial,
        },
    }
    return model, report


def _finite_epoch(row: object, epoch: int) -> bool:
    if not isinstance(row, dict) or row.get("epoch") != epoch:
        return False
    gradient = row.get("gradient")
    if not isinstance(gradient, dict):
        return False
    norm = gradient.get("total_l2_norm")
    loss = row.get("loss")
    return (
        type(loss) in (int, float) and isfinite(loss) and loss >= 0
        and gradient.get("finite") is True and gradient.get("nonzero") is True
        and type(norm) in (int, float) and isfinite(norm) and norm > 0
    )


def _verify_overfit_scores(
    payload: dict[str, Any], selected: pd.DataFrame, settings: TrainSettings,
) -> None:
    sample_ids = selected["sample_id"].astype(str).tolist()
    group_ids = selected["group_id"].tolist()
    history = payload.get("history")
    if (
        not isinstance(history, list) or not history or len(history) != settings.epochs
        or not all(_finite_epoch(row, index) for index, row in enumerate(history, start=1))
    ):
        raise ValueError("overfit report requires complete epochs with finite nonzero gradients")
    if (
        payload.get("training_sample_ids") != sample_ids
        or payload.get("training_group_ids") != group_ids
        or payload.get("training_samples") != len(sample_ids)
        or payload.get("validation_samples") != len(sample_ids)
        or payload.get("test_samples") != 0
    ):
        raise ValueError("overfit report differs from the frozen group-distinct cohort")

    try:
        evaluation = payload["final_evaluation"]
        summary = evaluation["summary"]
        samples = evaluation["samples"]
        reported_iou = summary["pooled"]["water_iou"]
        scored_ids = [row["sample_id"] for row in samples]
        counts = [
            [row[key] for row in samples]
            for key in ("true_positive", "false_positive", "false_negative")
        ]
    except (KeyError, TypeError) as error:
        raise ValueError("overfit report has incomplete measured water IoU evidence") from error
    if (
        scored_ids != sample_ids
        or summary.get("sample_count") != len(sample_ids)
        or any(type(value) is not int or value < 0 for column in counts for value in column)
    ):
        raise ValueError("overfit evaluation must score the frozen cohort with valid pixel counts")
    tp, fp, fn = map(sum, counts)
    union = tp + fp + fn
    target = settings.overfit_target_water_iou
    if (
        not union or target is None or payload.get("overfit_target_water_iou") != target
        or type(reported_iou) not in (int, float)
        or not isclose(reported_iou, tp / union, rel_tol=0, abs_tol=1e-12)
        or tp / union < target
    ):
        raise ValueError("overfit report does not meet the configured water IoU target")


def validate_overfit_report(
    report_path: Path,
    *,
    manifest_sha256: str,
    contract_sha256: str,
    config_path: Path,
    authorization_path: Path,
    authorization_receipt_sha256: str,
    refreeze_receipt_sha256: str | None,
    warm_settings: TrainSettings,
    train_frame: pd.DataFrame,
    device_type: str,
) -> dict[str, str]:
    """Verify the completed overfit experiment for this warm-training input."""
    report_bytes = report_path.read_bytes()
    payload = json.loads(report_bytes)
    if not isinstance(payload, dict) or payload.get("mode") != "overfit":
        raise ValueError("warm training requires an overfit-mode report")
    if payload.get("overfit_gate_passed") is not True:
        raise ValueError("warm training requires a passed overfit gate")
    if payload.get("manifest_sha256") != manifest_sha256:
        raise ValueError("overfit report belongs to a different manifest")

    artifact_manifest = TrainingArtifactManifest.model_validate_json(
        (report_path.parent / "artifact_manifest.json").read_bytes()
    )
    verify_training_artifact_manifest(artifact_manifest, report_path.parent)
    report_sha256 = hashlib.sha256(report_bytes).hexdigest()
    artifacts = {item.artifact_id: item.sha256 for item in artifact_manifest.artifacts}
    required_roles = {"training_report", "model_config", "model_weights", "preprocessing_contract"}
    if warm_settings.lora_rank:
        required_roles.add("segformer_lora_and_head")
    config_sha256 = _sha256(config_path)
    if (
        artifact_manifest.run_mode != "overfit"
        or not required_roles <= artifacts.keys()
        or len(artifacts) != len(artifact_manifest.artifacts)
        or artifacts["training_report"] != report_sha256
        or artifact_manifest.training_report.sha256 != report_sha256
        or artifact_manifest.source_manifest.sha256 != manifest_sha256
        or artifact_manifest.training_config.sha256 != config_sha256
        or artifact_manifest.run_authorization.sha256 != _sha256(authorization_path)
        or payload.get("authorization_receipt_sha256") != authorization_receipt_sha256
        or payload.get("post_review_refreeze_receipt_sha256") != refreeze_receipt_sha256
        or payload.get("data_contract_sha256") != contract_sha256
    ):
        raise ValueError("overfit artifact receipt does not match the current inputs and review")

    overfit_settings = TrainSettings.from_yaml(config_path, "overfit_gate")
    if (
        warm_settings != TrainSettings.from_yaml(config_path, "warm_training")
        or payload.get("settings_fingerprint") != _settings_fingerprint(overfit_settings, contract_sha256)
        or overfit_settings.lora_rank != warm_settings.lora_rank
        or payload.get("lora_rank", 0) != warm_settings.lora_rank
        or overfit_settings.image_size != warm_settings.image_size
        or overfit_settings.freeze_encoder != warm_settings.freeze_encoder
        or (payload.get("checkpoint"), payload.get("checkpoint_revision")) != (
            warm_settings.checkpoint, warm_settings.checkpoint_revision,
        )
        or str(payload.get("device", "")).split(":")[0] != device_type
    ):
        raise ValueError("overfit report belongs to a different training or accelerator profile")

    selected = select_overfit_samples(train_frame, sample_count=10, seed=overfit_settings.seed)
    _verify_overfit_scores(payload, selected, overfit_settings)
    return {
        "overfit_report_sha256": report_sha256,
        "overfit_artifact_receipt_sha256": artifact_manifest.receipt_sha256,
    }

def run_smoke_check(
    manifest_path: Path,
    contract_path: Path,
    settings: TrainSettings,
    *,
    sample_count: int = 10,
) -> dict[str, Any]:
    contract = DataContract.from_yaml(contract_path)
    frame = read_manifest(manifest_path)
    audit = audit_manifest_frame(frame, manifest_path, contract, asset_splits={"train"})
    if not audit.ok:
        raise ValueError(f"manifest audit failed: {audit.to_dict()}")
    images = frame[frame["modality"].eq("image")]
    generalization_claim_allowed = validate_evidence_tier(images, settings)
    train_images = frame[
        frame["modality"].eq("image") & frame["split"].eq("train")
    ]
    if len(train_images) < sample_count:
        raise ValueError(f"smoke check requires at least {sample_count} training images")
    selected = train_images.sample(n=sample_count, random_state=settings.seed)
    dataset = ManifestSegmentationDataset(
        selected,
        manifest_path,
        contract,
        image_size=settings.image_size,
        augment=False,
        seed=settings.seed,
        verify_sample_hashes=True,
    )
    batch = next(iter(DataLoader(dataset, batch_size=sample_count, shuffle=False)))
    pixel_values = batch["pixel_values"]
    labels = batch["labels"]
    validate_training_batch(pixel_values, labels)
    # This shape-only probe mirrors SegFormer's two-class, quarter-resolution
    # raw-logit contract without downloading or instantiating a model on the Mac.
    logits = functional.avg_pool2d(pixel_values[:, :2], kernel_size=4, stride=4)
    expected_shape = (
        sample_count,
        2,
        settings.image_size // 4,
        settings.image_size // 4,
    )
    if tuple(logits.shape) != expected_shape or not torch.isfinite(logits).all():
        raise RuntimeError("smoke logit probe produced an invalid tensor")
    return {
        "mode": "smoke",
        "evidence_tier": settings.evidence_tier,
        "claim_ceiling": settings.claim_ceiling,
        "generalization_claim_allowed": generalization_claim_allowed,
        "samples": sample_count,
        "sample_ids": list(batch["sample_id"]),
        "asset_audit_splits": ["train"],
        "pixel_values_shape": list(pixel_values.shape),
        "labels_shape": list(labels.shape),
        "raw_logits_shape": list(logits.shape),
        "raw_logits_finite": True,
        "label_values": sorted(int(value) for value in torch.unique(labels).tolist()),
        "note": "shape-only wiring evidence; no model-quality claim",
    }


class SegformerEdgeExport(nn.Module):
    def __init__(self, model: nn.Module) -> None:
        super().__init__()
        self.model = model

    def forward(self, pixel_values: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
        outputs = self.model(
            pixel_values=pixel_values,
            output_hidden_states=True,
            return_dict=True,
        )
        hidden_states = getattr(outputs, "hidden_states", None)
        if hidden_states is None:
            hidden_states = getattr(outputs, "encoder_hidden_states", None)
        if not hidden_states:
            raise RuntimeError("SegFormer checkpoint did not return encoder hidden states")
        hidden = hidden_states[-1]
        if hidden.ndim == 4:
            embedding = hidden.mean(dim=(2, 3))
        elif hidden.ndim == 3:
            embedding = hidden.mean(dim=1)
        else:
            embedding = hidden.flatten(start_dim=1)
        embedding = functional.normalize(embedding.float(), dim=1)
        return outputs.logits, embedding


def export_fixed_onnx(model: nn.Module, output: Path, *, image_size: int = 512) -> None:
    wrapper = SegformerEdgeExport(model.cpu().eval())
    example = torch.zeros((1, 3, image_size, image_size), dtype=torch.float32)
    output.parent.mkdir(parents=True, exist_ok=True)
    with torch.inference_mode():
        torch.onnx.export(
            wrapper,
            (example,),
            output,
            input_names=["pixel_values"],
            output_names=["logits", "embedding"],
            opset_version=18,
            dynamo=True,
            # The training artifact manifest binds one file, including its weights.
            external_data=False,
        )


def main(*, device_factory: Callable[[], torch.device] | None = None) -> None:
    parser = argparse.ArgumentParser(description="HydroShield SegFormer MVP training hooks")
    parser.add_argument("mode", choices=["smoke", "overfit", "train"])
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--contract", type=Path, required=True)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--checkpoint-dir", type=Path)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--overfit-report", type=Path)
    parser.add_argument("--authorization", type=Path)
    parser.add_argument("--device", choices=["auto", "cpu", "mps", "cuda"], default="auto")
    parser.add_argument("--export-onnx", action="store_true")
    args = parser.parse_args()
    if args.mode == "smoke":
        settings = TrainSettings.from_yaml(args.config, "smoke_test")
        report = run_smoke_check(args.manifest, args.contract, settings)
        args.output_dir.mkdir(parents=True, exist_ok=True)
        report_path = args.output_dir / "smoke_report.json"
        report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(report, indent=2))
        return
    section = "overfit_gate" if args.mode == "overfit" else "warm_training"
    settings = TrainSettings.from_yaml(args.config, section)
    if settings.require_tpu != (device_factory is not None):
        parser.error("select the TPU runner with a TPU profile, or the standard runner with its CUDA profile")
    if args.authorization is None:
        parser.error(f"{args.mode} requires --authorization")
    if args.mode == "train" and args.overfit_report is None:
        parser.error("train requires --overfit-report from the same manifest")
    model, report = run_training(
        args.manifest,
        args.contract,
        settings,
        device_name=args.device,
        overfit_samples=10 if args.mode == "overfit" else None,
        device_override=device_factory() if device_factory is not None else None,
        checkpoint_dir=args.checkpoint_dir,
        resume=args.resume,
        authorization_path=args.authorization,
        overfit_report_path=args.overfit_report,
        training_config_path=args.config,
    )
    args.output_dir.mkdir(parents=True, exist_ok=True)
    report_path = args.output_dir / f"{args.mode}_report.json"
    report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    (args.output_dir / "training_report.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8"
    )
    if args.mode == "overfit" and not report["overfit_gate_passed"]:
        raise ValueError(f"overfit learnability gate did not pass; see {report_path}")
    adapter_path = None
    model = model.cpu().eval()
    if settings.lora_rank:
        adapter_path = args.output_dir / "segformer_lora_and_head.safetensors"
        save_adapter_and_merge(model, adapter_path, validate_model_authorization(settings))
    model.save_pretrained(args.output_dir / "checkpoint", safe_serialization=True)
    onnx_path: Path | None = None
    if args.export_onnx:
        onnx_path = args.output_dir / "model_fp32.onnx"
        export_fixed_onnx(model, onnx_path, image_size=settings.image_size)
    artifact_manifest_path = write_training_artifact_manifest(
        output_dir=args.output_dir,
        source_manifest_path=args.manifest,
        training_config_path=args.config,
        authorization_path=args.authorization,
        training_report_path=args.output_dir / "training_report.json",
        run_mode=args.mode,
        training_contract=TrainingContract(
            checkpoint=settings.checkpoint,
            checkpoint_revision=str(settings.checkpoint_revision),
            image_size=settings.image_size,
            batch_size=settings.batch_size,
            epochs=settings.epochs,
            decoder_learning_rate=settings.decoder_learning_rate,
            encoder_learning_rate=settings.encoder_learning_rate,
            weight_decay=settings.weight_decay,
            seed=settings.seed,
            mixed_precision_requested=settings.mixed_precision,
            gradient_accumulation_steps=settings.gradient_accumulation_steps,
        ),
        test_role_status=str(report["test_role_status"]),
        claim_ceiling=str(report["claim_ceiling"]),
        onnx_path=onnx_path,
        adapter_path=adapter_path,
    )
    print(json.dumps(report["history"][-1], indent=2))
    print(f"Wrote training artifacts to {args.output_dir}")
    print(f"Wrote artifact manifest to {artifact_manifest_path}")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        write_cli_failure_report(error, sys.argv[1:])
        raise
