"""Typed, read-only coverage audit for a segmentation EDA receipt.

The audit answers a narrow question: what can the inspected image/mask corpus
support before any gradient update?  It does not inspect model predictions and
cannot grant training, generalization, contamination, product, or climate
claims.
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

import numpy as np
import pandas as pd
from pydantic import BaseModel, ConfigDict, Field


SHA256_PATTERN = r"^[0-9a-f]{64}$"
EXPECTED_SPLITS = ("train", "calibration", "test")
REQUIRED_COLUMNS = frozenset(
    {"sample_id", "split", "group_id", "water_fraction", "condition_tags"}
)


class ArtifactBinding(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    path: str
    sha256: str = Field(pattern=SHA256_PATTERN)


class DistributionSummary(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    count: int = Field(ge=1)
    minimum: float = Field(ge=0.0, le=1.0)
    p05: float = Field(ge=0.0, le=1.0)
    median: float = Field(ge=0.0, le=1.0)
    mean: float = Field(ge=0.0, le=1.0)
    p95: float = Field(ge=0.0, le=1.0)
    maximum: float = Field(ge=0.0, le=1.0)


class SplitCoverage(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    split: Literal["train", "calibration", "test"]
    sample_count: int = Field(ge=1)
    water_fraction: DistributionSummary
    negative_example_count: int = Field(ge=0)
    low_water_example_count: int = Field(ge=0)
    dominant_water_example_count: int = Field(ge=0)


class GroupCoverage(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    unique_group_count: int = Field(ge=1)
    repeated_group_count: int = Field(ge=0)
    samples_in_repeated_groups: int = Field(ge=0)
    publisher_capture_groups_available: Literal[False] = False


class ConditionCoverage(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    tagged_sample_count: int = Field(ge=0)
    untagged_sample_count: int = Field(ge=0)
    tag_counts: dict[str, int]
    required_operational_slices: tuple[str, ...]
    required_slices_with_evidence: tuple[str, ...]


class DuplicateReviewCoverage(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    review_status: str
    flagged_group_count: int = Field(ge=0)
    flagged_sample_count: int = Field(ge=0)
    human_acceptance_complete: bool


class VisionDataGapReceipt(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal[1] = 1
    study_class: Literal["PUBLIC_VISION_FEASIBILITY"] = "PUBLIC_VISION_FEASIBILITY"
    generated_at_utc: datetime
    eda_report: ArtifactBinding
    sample_metrics: ArtifactBinding
    duplicate_review_summary: ArtifactBinding
    sample_count: int = Field(ge=1)
    split_coverage: tuple[SplitCoverage, ...]
    overall_water_fraction: DistributionSummary
    negative_example_count: int = Field(ge=0)
    low_water_example_count: int = Field(ge=0)
    dominant_water_example_count: int = Field(ge=0)
    group_coverage: GroupCoverage
    condition_coverage: ConditionCoverage
    duplicate_review: DuplicateReviewCoverage
    learnability_data_gate_passed: bool
    overfit_data_gate_status: Literal["HOLD", "READY_FOR_AUTHORIZED_RUNTIME"]
    generalization_data_gate_passed: Literal[False] = False
    training_permitted: Literal[False] = False
    contamination_claim_permitted: Literal[False] = False
    target_site_generalization_claim_permitted: Literal[False] = False
    blockers: tuple[str, ...]
    strongest_current_evidence: tuple[str, str]
    permitted_next_action: str
    claim_ceiling: str
    receipt_sha256: str = Field(pattern=SHA256_PATTERN)


def audit_vision_data_gaps(
    *,
    eda_report_path: Path,
    sample_metrics_path: Path,
    duplicate_review_summary_path: Path,
    generated_at_utc: datetime | None = None,
) -> VisionDataGapReceipt:
    """Validate and summarize already-produced EDA without changing data."""

    eda = _load_object(eda_report_path)
    duplicate = _load_object(duplicate_review_summary_path)
    metrics = pd.read_csv(sample_metrics_path, keep_default_na=False)
    missing = sorted(REQUIRED_COLUMNS - set(metrics.columns))
    if missing:
        raise ValueError(f"sample metrics missing required columns: {missing}")
    if metrics.empty:
        raise ValueError("sample metrics cannot be empty")
    if metrics["sample_id"].astype(str).duplicated().any():
        raise ValueError("sample metrics contain duplicate sample_id values")
    group_ids = metrics["group_id"].astype(str).str.strip()
    if group_ids.eq("").any():
        raise ValueError("sample metrics contain empty group_id values")

    fractions = pd.to_numeric(metrics["water_fraction"], errors="coerce")
    if fractions.isna().any() or not np.isfinite(fractions.to_numpy()).all():
        raise ValueError("water_fraction values must be finite numbers")
    if ((fractions < 0.0) | (fractions > 1.0)).any():
        raise ValueError("water_fraction values must be between zero and one")
    metrics = metrics.assign(water_fraction=fractions)

    reported_count = int(eda.get("sample_count", -1))
    if reported_count != len(metrics):
        raise ValueError(
            f"EDA sample_count {reported_count} differs from metrics rows {len(metrics)}"
        )
    actual_split_counts = {
        str(key): int(value)
        for key, value in metrics["split"].value_counts().sort_index().items()
    }
    reported_split_counts = {
        str(key): int(value) for key, value in eda.get("split_counts", {}).items()
    }
    if actual_split_counts != reported_split_counts:
        raise ValueError("EDA split_counts differ from sample metrics")
    if set(actual_split_counts) != set(EXPECTED_SPLITS):
        raise ValueError("sample metrics must contain train, calibration and test")

    split_coverage = tuple(
        _split_coverage(split, metrics.loc[metrics["split"].eq(split)])
        for split in EXPECTED_SPLITS
    )
    group_counts = group_ids.value_counts()
    repeated = group_counts[group_counts > 1]
    tag_counts: Counter[str] = Counter()
    tagged_samples = 0
    for value in metrics["condition_tags"].astype(str):
        tags = _condition_tokens(value)
        if tags:
            tagged_samples += 1
            tag_counts.update(tags)
    required_slices = ("glare", "rain", "night", "shadow", "turbidity", "occlusion")
    available = tuple(tag for tag in required_slices if tag in tag_counts)

    review_status = str(duplicate.get("review_status", "unknown"))
    human_complete = review_status.lower() in {"accepted", "complete", "completed"}
    negative_count = int((fractions <= 0.01).sum())
    low_count = int((fractions <= 0.10).sum())
    dominant_count = int((fractions >= 0.95).sum())
    blockers: list[str] = []
    if not human_complete:
        blockers.append("PENDING_DUPLICATE_HUMAN_REVIEW")
    if negative_count == 0:
        blockers.append("NO_GENUINE_DRY_OR_NO_WATER_EXAMPLES")
    if low_count == 0:
        blockers.append("NO_LOW_WATER_OCCUPANCY_EXAMPLES")
    if tagged_samples == 0:
        blockers.append("NO_ENVIRONMENTAL_CONDITION_TAGS")
    elif len(available) != len(required_slices):
        blockers.append("ENVIRONMENTAL_SLICE_COVERAGE_INCOMPLETE")
    blockers.extend(
        (
            "PUBLISHER_CAPTURE_INDEPENDENCE_UNVERIFIABLE",
            "NO_AUTHORIZED_TARGET_SITE_HOLDOUT",
            "NO_LAB_CONFIRMED_CONTAMINATION_LABELS",
        )
    )

    learnability = bool(eda.get("learnability_data_gate_passed") is True)
    unsigned: dict[str, Any] = {
        "schema_version": 1,
        "study_class": "PUBLIC_VISION_FEASIBILITY",
        "generated_at_utc": generated_at_utc or datetime.now(timezone.utc),
        "eda_report": _binding(eda_report_path),
        "sample_metrics": _binding(sample_metrics_path),
        "duplicate_review_summary": _binding(duplicate_review_summary_path),
        "sample_count": int(len(metrics)),
        "split_coverage": split_coverage,
        "overall_water_fraction": _distribution(fractions),
        "negative_example_count": negative_count,
        "low_water_example_count": low_count,
        "dominant_water_example_count": dominant_count,
        "group_coverage": GroupCoverage(
            unique_group_count=int(group_counts.size),
            repeated_group_count=int(repeated.size),
            samples_in_repeated_groups=int(repeated.sum()),
        ),
        "condition_coverage": ConditionCoverage(
            tagged_sample_count=tagged_samples,
            untagged_sample_count=int(len(metrics) - tagged_samples),
            tag_counts=dict(sorted(tag_counts.items())),
            required_operational_slices=required_slices,
            required_slices_with_evidence=available,
        ),
        "duplicate_review": DuplicateReviewCoverage(
            review_status=review_status,
            flagged_group_count=int(duplicate.get("group_count", 0)),
            flagged_sample_count=int(duplicate.get("sample_count", 0)),
            human_acceptance_complete=human_complete,
        ),
        "learnability_data_gate_passed": learnability,
        "overfit_data_gate_status": (
            "READY_FOR_AUTHORIZED_RUNTIME"
            if learnability and human_complete
            else "HOLD"
        ),
        "generalization_data_gate_passed": False,
        "training_permitted": False,
        "contamination_claim_permitted": False,
        "target_site_generalization_claim_permitted": False,
        "blockers": tuple(dict.fromkeys(blockers)),
        "strongest_current_evidence": (
            "All declared image/mask rows passed structural and visual EDA.",
            "The correct binary mask mapping yields measurable water occupancy for exploratory learnability.",
        ),
        "permitted_next_action": (
            "Complete the accountable duplicate review, refreeze the manifest and "
            "input registry, then run only the authorized ten-image overfit gate. "
            "Collect genuine dry frames, environmental slices and an untouched "
            "authorized target-site holdout before any generalization study."
        ),
        "claim_ceiling": (
            "Exploratory water-mask learnability only. This receipt does not prove "
            "capture-independent generalization, utility-camera transfer, "
            "contamination detection, operator benefit or climate impact."
        ),
    }
    digest = _receipt_digest(unsigned)
    return VisionDataGapReceipt.model_validate({**unsigned, "receipt_sha256": digest})


def write_vision_data_gap_receipt(
    receipt: VisionDataGapReceipt, output_path: Path
) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(receipt.model_dump(mode="json"), indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return output_path


def verify_vision_data_gap_receipt(receipt: VisionDataGapReceipt) -> bool:
    """Reject a receipt whose content no longer matches its embedded digest."""

    unsigned = receipt.model_dump(mode="python", exclude={"receipt_sha256"})
    expected = _receipt_digest(unsigned)
    if receipt.receipt_sha256 != expected:
        raise ValueError("vision data-gap receipt SHA-256 mismatch")
    return True


def _split_coverage(split: str, frame: pd.DataFrame) -> SplitCoverage:
    if frame.empty:
        raise ValueError(f"split {split!r} cannot be empty")
    values = frame["water_fraction"]
    return SplitCoverage(
        split=split,
        sample_count=int(len(frame)),
        water_fraction=_distribution(values),
        negative_example_count=int((values <= 0.01).sum()),
        low_water_example_count=int((values <= 0.10).sum()),
        dominant_water_example_count=int((values >= 0.95).sum()),
    )


def _distribution(values: pd.Series) -> DistributionSummary:
    array = values.to_numpy(dtype=np.float64)
    return DistributionSummary(
        count=int(array.size),
        minimum=float(np.min(array)),
        p05=float(np.quantile(array, 0.05)),
        median=float(np.median(array)),
        mean=float(np.mean(array)),
        p95=float(np.quantile(array, 0.95)),
        maximum=float(np.max(array)),
    )


def _condition_tokens(value: str) -> tuple[str, ...]:
    normalized = value.replace(",", ";").replace("|", ";")
    return tuple(token.strip().lower() for token in normalized.split(";") if token.strip())


def _binding(path: Path) -> ArtifactBinding:
    return ArtifactBinding(path=str(path.resolve()), sha256=_sha256(path))


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _load_object(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"expected JSON object: {path}")
    return payload


def _receipt_digest(payload: dict[str, Any]) -> str:
    serializable = {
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
        serializable, sort_keys=True, separators=(",", ":"), default=str
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()
