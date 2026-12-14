"""Read-only audit of an externally produced segmentation-model candidate.

This module deliberately does not load PyTorch weights, train a model, alter the
external workspace, or promote an artifact.  It answers the narrower question:
"what evidence is actually present, and what is still missing before this
candidate can enter the controlled HydroShield evaluation path?"
"""

from __future__ import annotations

import csv
import hashlib
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field
from PIL import Image, UnidentifiedImageError


SHA256_PATTERN = r"^[0-9a-f]{64}$"
EXPECTED_SPLITS = ("train", "val", "test")
GROUP_COLUMNS = ("group_id", "camera_id", "sequence_id", "site_id", "event_id")
REQUIRED_RUN_EVIDENCE = (
    "authorization_binding",
    "manifest_sha256_binding",
    "code_revision",
    "random_seed",
    "environment_lock",
    "optimizer_or_checkpoint_state",
    "machine_readable_loss_history",
    "finite_gradient_receipt",
    "grouped_split_receipt",
    "calibration_receipt",
    "locked_test_receipt",
    "onnx_parity_receipt",
    "target_device_runtime_receipt",
)


class ArtifactDigest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    artifact_id: str
    path: str
    exists: bool
    size_bytes: int | None = None
    sha256: str | None = Field(default=None, pattern=SHA256_PATTERN)


class ModelConfigAudit(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    architecture: str | None
    declared_num_labels: int | None
    id2label: dict[str, str] | None
    label2id: dict[str, int] | None
    semantic_loss_ignore_index: int | None
    binary_label_contract_complete: bool
    warnings: tuple[str, ...]


class OnnxAudit(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    checked: bool
    structurally_valid: bool
    inputs: tuple[str, ...]
    outputs: tuple[str, ...]
    error_code: str | None


class SplitAudit(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    split: Literal["train", "val", "test"]
    csv_path: str
    row_count: int
    columns: tuple[str, ...]
    source_counts: dict[str, int]
    missing_image_paths: int
    missing_mask_paths: int
    duplicate_image_rows: int
    duplicate_mask_rows: int
    absolute_path_rows: int
    noncanonical_root_rows: int
    grouping_columns_present: tuple[str, ...]
    content_hash_columns_present: tuple[str, ...]


class MaskSemanticAudit(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    declared_contract: str
    masks_scanned: int
    decode_failures: int
    label_pixel_counts: dict[str, int]
    valid_pixel_count: int
    correct_water_fraction_of_valid_pixels: float | None
    nonzero_positive_fraction_of_all_pixels: float | None
    masks_affected_by_nonzero_binarization: int
    pixels_mislabeled_by_nonzero_binarization: int
    nonzero_binarization_safe: bool


class DatasetAudit(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    manifest: ArtifactDigest
    declared_current_total: int | None
    declared_target_total: int | None
    declared_sources: tuple[str, ...]
    planned_sources: dict[str, str]
    split_rows_total: int
    splits: tuple[SplitAudit, ...]
    mask_semantics: MaskSemanticAudit
    cross_split_image_path_overlaps: int
    cross_split_mask_path_overlaps: int
    capture_independence_verifiable: bool
    split_contract_complete: bool


class RunEvidenceAudit(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    narrative_report: ArtifactDigest
    machine_readable_evidence_files: tuple[str, ...]
    required_evidence: tuple[str, ...]
    missing_required_evidence: tuple[str, ...]


class TrainingCodeAudit(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    reviewed_scripts: tuple[ArtifactDigest, ...]
    observed_unsafe_patterns: tuple[str, ...]
    candidate_bound_to_reviewed_code: Literal[False] = False
    label_contract_implementation_verified: Literal[False] = False


class ModelCandidateAuditReceipt(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal[1] = 1
    study_class: Literal["EXPLORATORY_PUBLIC_VISION"] = "EXPLORATORY_PUBLIC_VISION"
    generated_at_utc: datetime
    external_root: str
    candidate_status: Literal[
        "INCOMPLETE_ARTIFACT_SET", "UNVERIFIED_PARTIAL_CPU_CANDIDATE"
    ]
    promotion_decision: Literal["HOLD"] = "HOLD"
    artifacts: tuple[ArtifactDigest, ...]
    config: ModelConfigAudit
    onnx: OnnxAudit
    candidate_weights_differ_from_pretrained: bool | None
    dataset: DatasetAudit
    training_code: TrainingCodeAudit
    run_evidence: RunEvidenceAudit
    blockers: tuple[str, ...]
    permitted_next_action: str
    contamination_claim_permitted: Literal[False] = False
    target_site_generalization_claim_permitted: Literal[False] = False
    product_performance_claim_permitted: Literal[False] = False
    external_state_changed: Literal[False] = False
    claim_ceiling: str
    receipt_sha256: str = Field(pattern=SHA256_PATTERN)


def audit_model_candidate(
    external_root: Path,
    *,
    generated_at_utc: datetime | None = None,
) -> ModelCandidateAuditReceipt:
    """Inspect a candidate directory and return a fail-closed typed receipt."""

    root = external_root.expanduser().resolve()
    model_root = root / "models" / "segformer-b0-water"
    pretrained_root = root / "models" / "segformer-b0-pretrained"
    paths = {
        "candidate_config": model_root / "config.json",
        "candidate_preprocessor": model_root / "preprocessor_config.json",
        "candidate_weights": model_root / "model.safetensors",
        "candidate_onnx": model_root / "segformer_water.onnx",
        "candidate_onnx_data": model_root / "segformer_water.onnx.data",
        "pretrained_weights": pretrained_root / "model.safetensors",
    }
    artifacts = tuple(_artifact_digest(name, path) for name, path in paths.items())
    by_id = {item.artifact_id: item for item in artifacts}

    config = _audit_model_config(paths["candidate_config"])
    onnx = _audit_onnx(paths["candidate_onnx"])
    dataset = _audit_dataset(root)
    training_code = _audit_training_code(root)
    run_evidence = _audit_run_evidence(root)

    candidate_digest = by_id["candidate_weights"].sha256
    pretrained_digest = by_id["pretrained_weights"].sha256
    weights_differ = (
        candidate_digest != pretrained_digest
        if candidate_digest is not None and pretrained_digest is not None
        else None
    )

    blockers: list[str] = []
    if any(not item.exists for item in artifacts if item.artifact_id != "candidate_onnx_data"):
        blockers.append("INCOMPLETE_MODEL_ARTIFACT_SET")
    if not config.binary_label_contract_complete:
        blockers.append("BINARY_LABEL_CONTRACT_NOT_SERIALIZED")
    if not onnx.structurally_valid:
        blockers.append("ONNX_STRUCTURE_NOT_VERIFIED")
    if not dataset.split_contract_complete:
        blockers.append("SPLIT_CONTRACT_INCOMPLETE")
    if not dataset.capture_independence_verifiable:
        blockers.append("CAPTURE_INDEPENDENCE_NOT_VERIFIABLE")
    if not dataset.mask_semantics.nonzero_binarization_safe:
        blockers.append("NONZERO_MASK_BINARIZATION_VIOLATES_LABEL_CONTRACT")
    if training_code.observed_unsafe_patterns:
        blockers.append("DISCOVERED_LOADER_VIOLATES_MASK_CONTRACT")
    blockers.append("TRAINING_CODE_NOT_BOUND_TO_CANDIDATE")
    if dataset.cross_split_image_path_overlaps or dataset.cross_split_mask_path_overlaps:
        blockers.append("CROSS_SPLIT_PATH_OVERLAP")
    if any(split.noncanonical_root_rows for split in dataset.splits):
        blockers.append("NONPORTABLE_ABSOLUTE_SPLIT_PATHS")
    if run_evidence.missing_required_evidence:
        blockers.append("MACHINE_READABLE_RUN_EVIDENCE_INCOMPLETE")
    blockers.extend(
        (
            "DUPLICATE_REVIEW_NOT_HUMAN_ACCEPTED",
            "NO_GENUINE_DRY_OR_NO_WATER_EVALUATION_SET",
            "NO_ENVIRONMENTAL_SLICE_LABELS",
            "NO_AUTHORIZED_TARGET_SITE_HOLDOUT",
            "NO_LAB_CONFIRMED_CONTAMINATION_LABELS",
        )
    )
    blockers = list(dict.fromkeys(blockers))

    required_artifacts_exist = all(
        item.exists for item in artifacts if item.artifact_id != "candidate_onnx_data"
    )
    unsigned: dict[str, Any] = {
        "schema_version": 1,
        "study_class": "EXPLORATORY_PUBLIC_VISION",
        "generated_at_utc": generated_at_utc or datetime.now(timezone.utc),
        "external_root": str(root),
        "candidate_status": (
            "UNVERIFIED_PARTIAL_CPU_CANDIDATE"
            if required_artifacts_exist
            else "INCOMPLETE_ARTIFACT_SET"
        ),
        "promotion_decision": "HOLD",
        "artifacts": artifacts,
        "config": config,
        "onnx": onnx,
        "candidate_weights_differ_from_pretrained": weights_differ,
        "dataset": dataset,
        "training_code": training_code,
        "run_evidence": run_evidence,
        "blockers": tuple(blockers),
        "permitted_next_action": (
            "Do not evaluate or deploy this candidate. Resolve the controlled "
            "duplicate review, rebuild a portable hash-bound grouped manifest, "
            "then run the authorized ten-image CUDA overfit gate with nearest-"
            "neighbour mask transforms, finite-gradient evidence and a machine-"
            "readable receipt."
        ),
        "contamination_claim_permitted": False,
        "target_site_generalization_claim_permitted": False,
        "product_performance_claim_permitted": False,
        "external_state_changed": False,
        "claim_ceiling": (
            "The files establish only that an unverified partial CPU candidate "
            "and an ONNX structure exist. They do not establish correct label "
            "learning, independent validation, target-site transfer, drinking-"
            "water contamination detection, operator benefit or climate impact."
        ),
    }
    digest = _payload_sha256(unsigned)
    return ModelCandidateAuditReceipt.model_validate(
        {**unsigned, "receipt_sha256": digest}
    )


def write_model_candidate_audit(
    receipt: ModelCandidateAuditReceipt, output: Path
) -> Path:
    if output.exists():
        raise FileExistsError(f"model candidate audit already exists: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(receipt.model_dump(mode="json"), indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return output


def _audit_model_config(path: Path) -> ModelConfigAudit:
    warnings: list[str] = []
    payload = _read_json_object(path)
    architectures = payload.get("architectures")
    architecture = (
        str(architectures[0])
        if isinstance(architectures, list) and architectures
        else None
    )
    num_labels = payload.get("num_labels")
    declared_num_labels = num_labels if isinstance(num_labels, int) else None
    raw_id2label = payload.get("id2label")
    id2label = (
        {str(key): str(value) for key, value in raw_id2label.items()}
        if isinstance(raw_id2label, dict)
        else None
    )
    raw_label2id = payload.get("label2id")
    label2id = (
        {str(key): int(value) for key, value in raw_label2id.items()}
        if isinstance(raw_label2id, dict)
        and all(isinstance(value, int) for value in raw_label2id.values())
        else None
    )
    ignore = payload.get("semantic_loss_ignore_index")
    ignore_index = ignore if isinstance(ignore, int) else None
    expected_id2label = {"0": "background", "1": "water"}
    expected_label2id = {"background": 0, "water": 1}
    complete = (
        declared_num_labels == 2
        and id2label == expected_id2label
        and label2id == expected_label2id
        and ignore_index == 255
    )
    if declared_num_labels != 2:
        warnings.append("num_labels=2 is not serialized in candidate config")
    if id2label != expected_id2label or label2id != expected_label2id:
        warnings.append("background/water label mappings are absent or inconsistent")
    if ignore_index != 255:
        warnings.append("ignore index 255 is absent or inconsistent")
    return ModelConfigAudit(
        architecture=architecture,
        declared_num_labels=declared_num_labels,
        id2label=id2label,
        label2id=label2id,
        semantic_loss_ignore_index=ignore_index,
        binary_label_contract_complete=complete,
        warnings=tuple(warnings),
    )


def _audit_onnx(path: Path) -> OnnxAudit:
    if not path.is_file():
        return OnnxAudit(
            checked=False,
            structurally_valid=False,
            inputs=(),
            outputs=(),
            error_code="ONNX_FILE_MISSING",
        )
    try:
        import onnx

        model = onnx.load(path, load_external_data=True)
        onnx.checker.check_model(model)
        return OnnxAudit(
            checked=True,
            structurally_valid=True,
            inputs=tuple(item.name for item in model.graph.input),
            outputs=tuple(item.name for item in model.graph.output),
            error_code=None,
        )
    except Exception as exc:  # pragma: no cover - type depends on ONNX version
        return OnnxAudit(
            checked=True,
            structurally_valid=False,
            inputs=(),
            outputs=(),
            error_code=type(exc).__name__.upper(),
        )


def _audit_dataset(root: Path) -> DatasetAudit:
    manifest_path = root / "data" / "union" / "manifest.json"
    manifest = _artifact_digest("union_manifest", manifest_path)
    payload = _read_json_object(manifest_path)
    declared_current_total = _optional_int(payload.get("current_total"))
    declared_target_total = _optional_int(payload.get("target_total"))
    datasets = payload.get("datasets")
    declared_sources = tuple(
        str(item.get("name"))
        for item in datasets
        if isinstance(item, dict) and item.get("name")
    ) if isinstance(datasets, list) else ()
    planned = payload.get("planned_datasets")
    planned_sources = {
        str(item.get("name")): str(item.get("status"))
        for item in planned
        if isinstance(item, dict) and item.get("name") and item.get("status")
    } if isinstance(planned, list) else {}

    split_audits: list[SplitAudit] = []
    split_images: dict[str, set[str]] = {}
    split_masks: dict[str, set[str]] = {}
    for split in EXPECTED_SPLITS:
        csv_path = root / "data" / "union" / "splits" / f"{split}.csv"
        audit, images, masks = _audit_split(split, csv_path, root)
        split_audits.append(audit)
        split_images[split] = images
        split_masks[split] = masks

    all_mask_paths = set().union(*split_masks.values())
    mask_semantics = _audit_mask_semantics(all_mask_paths)
    image_overlaps = _pairwise_overlap_count(split_images)
    mask_overlaps = _pairwise_overlap_count(split_masks)
    grouping_present = all(item.grouping_columns_present for item in split_audits)
    hash_columns_present = all(
        set(item.content_hash_columns_present) == {"image_sha256", "mask_sha256"}
        for item in split_audits
    )
    paths_complete = all(
        item.row_count > 0
        and item.missing_image_paths == 0
        and item.missing_mask_paths == 0
        for item in split_audits
    )
    split_contract_complete = (
        paths_complete
        and grouping_present
        and hash_columns_present
        and image_overlaps == 0
        and mask_overlaps == 0
    )
    return DatasetAudit(
        manifest=manifest,
        declared_current_total=declared_current_total,
        declared_target_total=declared_target_total,
        declared_sources=declared_sources,
        planned_sources=planned_sources,
        split_rows_total=sum(item.row_count for item in split_audits),
        splits=tuple(split_audits),
        mask_semantics=mask_semantics,
        cross_split_image_path_overlaps=image_overlaps,
        cross_split_mask_path_overlaps=mask_overlaps,
        capture_independence_verifiable=grouping_present,
        split_contract_complete=split_contract_complete,
    )


def _audit_mask_semantics(mask_paths: set[str]) -> MaskSemanticAudit:
    label_counts: Counter[int] = Counter()
    affected_masks = 0
    decode_failures = 0
    for raw_path in sorted(mask_paths):
        try:
            with Image.open(raw_path) as image:
                histogram = image.convert("L").histogram()
        except (FileNotFoundError, OSError, UnidentifiedImageError):
            decode_failures += 1
            continue
        labels_in_mask = {label for label, count in enumerate(histogram) if count}
        if labels_in_mask & {2, 4, 255}:
            affected_masks += 1
        label_counts.update(
            {label: count for label, count in enumerate(histogram) if count}
        )
    mislabeled = sum(label_counts[label] for label in (2, 4, 255))
    valid_pixels = sum(label_counts[label] for label in (0, 1, 2))
    total_pixels = sum(label_counts.values())
    return MaskSemanticAudit(
        declared_contract="1=water; 0/2=background; 4/255=ignore",
        masks_scanned=len(mask_paths) - decode_failures,
        decode_failures=decode_failures,
        label_pixel_counts={str(key): value for key, value in sorted(label_counts.items())},
        valid_pixel_count=valid_pixels,
        correct_water_fraction_of_valid_pixels=(
            label_counts[1] / valid_pixels if valid_pixels else None
        ),
        nonzero_positive_fraction_of_all_pixels=(
            sum(count for label, count in label_counts.items() if label > 0)
            / total_pixels
            if total_pixels
            else None
        ),
        masks_affected_by_nonzero_binarization=affected_masks,
        pixels_mislabeled_by_nonzero_binarization=mislabeled,
        nonzero_binarization_safe=(decode_failures == 0 and mislabeled == 0),
    )


def _audit_training_code(root: Path) -> TrainingCodeAudit:
    reviewed: list[ArtifactDigest] = []
    patterns: set[str] = set()
    for path in sorted(root.glob("*.py")):
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        relevant = any(
            marker in text
            for marker in ("Segformer", "SegFormer", "mask", "Dataset")
        )
        if not relevant:
            continue
        reviewed.append(_artifact_digest(f"training_script:{path.name}", path))
        compact = text.replace(" ", "")
        if "mask=(mask>0)" in compact or "(mask>0).astype" in compact:
            patterns.add("NONZERO_MASK_BINARIZATION")
        explicit_nearest = (
            "Resampling.NEAREST" in text
            or "Image.NEAREST" in text
            or "resample=0" in compact
        )
        if "mask.resize((512,512))" in compact and not explicit_nearest:
            patterns.add("MASK_RESIZE_WITHOUT_EXPLICIT_NEAREST")
    return TrainingCodeAudit(
        reviewed_scripts=tuple(reviewed),
        observed_unsafe_patterns=tuple(sorted(patterns)),
    )


def _audit_split(
    split: str, csv_path: Path, root: Path
) -> tuple[SplitAudit, set[str], set[str]]:
    if not csv_path.is_file():
        return (
            SplitAudit(
                split=split,
                csv_path=str(csv_path),
                row_count=0,
                columns=(),
                source_counts={},
                missing_image_paths=0,
                missing_mask_paths=0,
                duplicate_image_rows=0,
                duplicate_mask_rows=0,
                absolute_path_rows=0,
                noncanonical_root_rows=0,
                grouping_columns_present=(),
                content_hash_columns_present=(),
            ),
            set(),
            set(),
        )
    with csv_path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        columns = tuple(reader.fieldnames or ())
        rows = list(reader)
    images = [str(row.get("image_path", "")).strip() for row in rows]
    masks = [str(row.get("mask_path", "")).strip() for row in rows]
    canonical_root = str(root)
    absolute_rows = sum(
        1
        for image, mask in zip(images, masks, strict=True)
        if Path(image).is_absolute() or Path(mask).is_absolute()
    )
    noncanonical_rows = sum(
        1
        for image, mask in zip(images, masks, strict=True)
        if not image.startswith(canonical_root) or not mask.startswith(canonical_root)
    )
    return (
        SplitAudit(
            split=split,
            csv_path=str(csv_path),
            row_count=len(rows),
            columns=columns,
            source_counts=dict(Counter(str(row.get("source", "")) for row in rows)),
            missing_image_paths=sum(1 for item in images if not Path(item).is_file()),
            missing_mask_paths=sum(1 for item in masks if not Path(item).is_file()),
            duplicate_image_rows=len(images) - len(set(images)),
            duplicate_mask_rows=len(masks) - len(set(masks)),
            absolute_path_rows=absolute_rows,
            noncanonical_root_rows=noncanonical_rows,
            grouping_columns_present=tuple(
                column for column in GROUP_COLUMNS if column in columns
            ),
            content_hash_columns_present=tuple(
                column for column in ("image_sha256", "mask_sha256") if column in columns
            ),
        ),
        set(images),
        set(masks),
    )


def _audit_run_evidence(root: Path) -> RunEvidenceAudit:
    report = _artifact_digest("narrative_training_report", root / "training_report.md")
    search_roots = (root / "models", root / "artifacts", root / "reports")
    evidence_files: list[str] = []
    for search_root in search_roots:
        if not search_root.is_dir():
            continue
        for path in search_root.rglob("*.json"):
            name = path.name.lower()
            if any(token in name for token in ("receipt", "metric", "history", "run")):
                evidence_files.append(str(path))
    # Presence alone does not prove each required semantic contract. Until a
    # controlled validator binds those files, fail closed on all requirements.
    return RunEvidenceAudit(
        narrative_report=report,
        machine_readable_evidence_files=tuple(sorted(evidence_files)),
        required_evidence=REQUIRED_RUN_EVIDENCE,
        missing_required_evidence=REQUIRED_RUN_EVIDENCE,
    )


def _artifact_digest(artifact_id: str, path: Path) -> ArtifactDigest:
    exists = path.is_file()
    return ArtifactDigest(
        artifact_id=artifact_id,
        path=str(path),
        exists=exists,
        size_bytes=path.stat().st_size if exists else None,
        sha256=_sha256(path) if exists else None,
    )


def _read_json_object(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _optional_int(value: Any) -> int | None:
    return value if isinstance(value, int) else None


def _pairwise_overlap_count(items: dict[str, set[str]]) -> int:
    pairs = (("train", "val"), ("train", "test"), ("val", "test"))
    return sum(len(items[left] & items[right]) for left, right in pairs)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _payload_sha256(payload: dict[str, Any]) -> str:
    encoded = json.dumps(
        payload,
        default=_json_default,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _json_default(value: Any) -> Any:
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json")
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, tuple):
        return list(value)
    raise TypeError(f"unsupported JSON value: {type(value).__name__}")
