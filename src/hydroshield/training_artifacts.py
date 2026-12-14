"""Typed artifact dossier for one completed supervised vision run."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from backend.app.vision.preprocess import IMAGENET_MEAN, IMAGENET_STD


SHA256_PATTERN = r"^[0-9a-f]{64}$"


class InputBinding(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    path: str
    sha256: str = Field(pattern=SHA256_PATTERN)


class StoredArtifact(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    artifact_id: str
    relative_path: str
    sha256: str = Field(pattern=SHA256_PATTERN)
    size_bytes: int = Field(ge=1)
    media_type: str


class PreprocessingContract(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal[1] = 1
    image_size: int = Field(ge=4)
    color_order: Literal["RGB"] = "RGB"
    spatial_transform: Literal["letterbox_preserve_aspect_ratio"] = (
        "letterbox_preserve_aspect_ratio"
    )
    image_interpolation: Literal["bilinear"] = "bilinear"
    mask_interpolation: Literal["nearest"] = "nearest"
    image_pad_value: Literal[0] = 0
    mask_ignore_value: Literal[255] = 255
    image_mean: tuple[float, float, float]
    image_std: tuple[float, float, float]
    label_mapping: dict[str, int]
    water_probability_threshold: float = Field(ge=0.0, le=1.0)
    onnx_input_name: Literal["pixel_values"] = "pixel_values"
    onnx_output_names: tuple[Literal["logits", "embedding"], ...] = (
        "logits",
        "embedding",
    )


class TrainingContract(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    optimizer: Literal["AdamW"] = "AdamW"
    loss: Literal["cross_entropy_plus_soft_dice"] = (
        "cross_entropy_plus_soft_dice"
    )
    checkpoint: str
    checkpoint_revision: str
    image_size: int = Field(ge=4)
    batch_size: int = Field(ge=1)
    epochs: int = Field(ge=1)
    decoder_learning_rate: float = Field(gt=0.0)
    encoder_learning_rate: float = Field(gt=0.0)
    weight_decay: float = Field(ge=0.0)
    seed: int = Field(ge=0)
    mixed_precision_requested: bool
    gradient_accumulation_steps: int = Field(ge=1)


class TrainingArtifactManifest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal[1] = 1
    study_class: Literal["PUBLIC_VISION_FEASIBILITY"] = "PUBLIC_VISION_FEASIBILITY"
    generated_at_utc: datetime
    run_mode: Literal["overfit", "train"]
    promotion_status: Literal["HOLD"] = "HOLD"
    source_manifest: InputBinding
    training_config: InputBinding
    run_authorization: InputBinding
    training_report: InputBinding
    training_contract: TrainingContract
    preprocessing_contract: PreprocessingContract
    artifacts: tuple[StoredArtifact, ...]
    test_role_status: str
    claim_ceiling: str
    release_permitted: Literal[False] = False
    contamination_claim_permitted: Literal[False] = False
    receipt_sha256: str = Field(pattern=SHA256_PATTERN)


def write_training_artifact_manifest(
    *,
    output_dir: Path,
    source_manifest_path: Path,
    training_config_path: Path,
    authorization_path: Path,
    training_report_path: Path,
    run_mode: Literal["overfit", "train"],
    training_contract: TrainingContract,
    test_role_status: str,
    claim_ceiling: str,
    onnx_path: Path | None = None,
    adapter_path: Path | None = None,
    generated_at_utc: datetime | None = None,
) -> Path:
    """Write preprocessing and artifact receipts after a completed run."""

    root = output_dir.resolve()
    checkpoint_root = root / "checkpoint"
    config_path = checkpoint_root / "config.json"
    weights_path = checkpoint_root / "model.safetensors"
    for required in (
        source_manifest_path,
        training_config_path,
        authorization_path,
        training_report_path,
        config_path,
        weights_path,
    ):
        if not required.is_file():
            raise FileNotFoundError(f"required training artifact missing: {required}")
    for optional in (onnx_path, adapter_path):
        if optional is not None and not optional.is_file():
            raise FileNotFoundError(f"requested training artifact missing: {optional}")

    preprocessing = PreprocessingContract(
        image_size=training_contract.image_size,
        image_mean=tuple(float(value) for value in IMAGENET_MEAN),
        image_std=tuple(float(value) for value in IMAGENET_STD),
        label_mapping={"background": 0, "water": 1, "ignore": 255},
        water_probability_threshold=0.5,
    )
    preprocessing_path = root / "preprocessing_contract.json"
    preprocessing_path.write_text(
        json.dumps(preprocessing.model_dump(mode="json"), indent=2, sort_keys=True)
        + "\n",
        encoding="utf-8",
    )

    artifact_specs = [
        ("model_config", config_path, "application/json"),
        ("model_weights", weights_path, "application/octet-stream"),
        ("preprocessing_contract", preprocessing_path, "application/json"),
        ("training_report", training_report_path, "application/json"),
    ]
    if onnx_path is not None:
        artifact_specs.append(("onnx_fp32", onnx_path, "application/onnx"))
    if adapter_path is not None:
        artifact_specs.append(("segformer_lora_and_head", adapter_path, "application/octet-stream"))
    artifacts = tuple(
        _stored_artifact(root, artifact_id, path, media_type)
        for artifact_id, path, media_type in artifact_specs
    )
    unsigned: dict[str, Any] = {
        "schema_version": 1,
        "study_class": "PUBLIC_VISION_FEASIBILITY",
        "generated_at_utc": generated_at_utc or datetime.now(timezone.utc),
        "run_mode": run_mode,
        "promotion_status": "HOLD",
        "source_manifest": _input_binding(source_manifest_path),
        "training_config": _input_binding(training_config_path),
        "run_authorization": _input_binding(authorization_path),
        "training_report": _input_binding(training_report_path),
        "training_contract": training_contract,
        "preprocessing_contract": preprocessing,
        "artifacts": artifacts,
        "test_role_status": test_role_status,
        "claim_ceiling": claim_ceiling,
        "release_permitted": False,
        "contamination_claim_permitted": False,
    }
    receipt = TrainingArtifactManifest.model_validate(
        {**unsigned, "receipt_sha256": _receipt_digest(unsigned)}
    )
    target = root / "artifact_manifest.json"
    target.write_text(
        json.dumps(receipt.model_dump(mode="json"), indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return target


def verify_training_artifact_manifest(
    manifest: TrainingArtifactManifest, output_dir: Path
) -> bool:
    unsigned = manifest.model_dump(mode="python", exclude={"receipt_sha256"})
    if manifest.receipt_sha256 != _receipt_digest(unsigned):
        raise ValueError("training artifact manifest SHA-256 mismatch")
    root = output_dir.resolve()
    for artifact in manifest.artifacts:
        path = _resolve_training_artifact(root, artifact)
        if not path.is_file():
            raise FileNotFoundError(f"training artifact missing: {path}")
        if path.stat().st_size != artifact.size_bytes or _sha256(path) != artifact.sha256:
            raise ValueError(f"training artifact integrity mismatch: {path}")
    return True


def _resolve_training_artifact(root: Path, artifact: StoredArtifact) -> Path:
    path = (root / artifact.relative_path).resolve()
    if not path.is_relative_to(root):
        raise ValueError("training artifact escapes output directory")
    return path


def read_verified_training_artifact(run_dir: Path, artifact: StoredArtifact) -> bytes:
    """Return the exact bytes that match the dossier entry."""
    path = _resolve_training_artifact(run_dir.resolve(), artifact)
    data = path.read_bytes()
    if len(data) != artifact.size_bytes or hashlib.sha256(data).hexdigest() != artifact.sha256:
        raise ValueError(f"training artifact integrity mismatch: {path}")
    return data


def _input_binding(path: Path) -> InputBinding:
    return InputBinding(path=str(path.resolve()), sha256=_sha256(path))


def _stored_artifact(
    root: Path, artifact_id: str, path: Path, media_type: str
) -> StoredArtifact:
    resolved = path.resolve()
    try:
        relative = resolved.relative_to(root).as_posix()
    except ValueError as exc:
        raise ValueError(f"stored artifact must be inside output directory: {path}") from exc
    size = resolved.stat().st_size
    if size < 1:
        raise ValueError(f"stored artifact cannot be empty: {path}")
    return StoredArtifact(
        artifact_id=artifact_id,
        relative_path=relative,
        sha256=_sha256(resolved),
        size_bytes=size,
        media_type=media_type,
    )


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _receipt_digest(payload: dict[str, Any]) -> str:
    normalized = {
        key: (
            value.model_dump(mode="json")
            if isinstance(value, BaseModel)
            else [item.model_dump(mode="json") for item in value]
            if isinstance(value, tuple) and value and isinstance(value[0], BaseModel)
            else value
        )
        for key, value in payload.items()
    }
    encoded = json.dumps(
        normalized, sort_keys=True, separators=(",", ":"), default=str
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()
