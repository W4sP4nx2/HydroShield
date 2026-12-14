"""Contracts and deterministic packaging for a reviewed vision-data bundle."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path, PurePosixPath
from typing import Any, Literal
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from pydantic import BaseModel, ConfigDict, Field

from hydroshield.duplicate_review import (
    DuplicateReviewDecisionFile,
    DuplicateReviewReceipt,
    _finalize_duplicate_review_snapshot,
)


SHA256_PATTERN = r"^[0-9a-f]{64}$"
FIXED_ZIP_TIMESTAMP = (2026, 1, 1, 0, 0, 0)


class PostReviewRefreezeReceipt(BaseModel):
    """Immutable lineage receipt for one filtered and re-audited bundle."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal[1] = 1
    study_class: Literal["PUBLIC_VISION_FEASIBILITY"] = "PUBLIC_VISION_FEASIBILITY"
    dataset: Literal["mastr1325"] = "mastr1325"
    source_manifest_sha256: str = Field(pattern=SHA256_PATTERN)
    source_sample_count: int = Field(ge=1)
    decision_file_sha256: str = Field(pattern=SHA256_PATTERN)
    duplicate_review_receipt_sha256: str = Field(pattern=SHA256_PATTERN)
    excluded_sample_ids: tuple[str, ...]
    output_manifest_sha256: str = Field(pattern=SHA256_PATTERN)
    output_sample_count: int = Field(ge=1)
    split_counts: dict[str, int]
    manifest_audit_sha256: str = Field(pattern=SHA256_PATTERN)
    vision_eda_sha256: str = Field(pattern=SHA256_PATTERN)
    evidence_bundle_refreeze_complete: Literal[True] = True
    training_permitted: Literal[False] = False
    next_action: str
    claim_ceiling: str
    receipt_sha256: str = Field(pattern=SHA256_PATTERN)


class DataArchiveReceipt(BaseModel):
    """Hash and inventory for a deterministic external data archive."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal[1] = 1
    archive_name: Literal["HydroShield-segmentation-data.zip"]
    archive_sha256: str = Field(pattern=SHA256_PATTERN)
    file_count: int = Field(ge=1)
    size_bytes: int = Field(ge=1)
    bundle_manifest_path: str
    training_permitted: Literal[False] = False
    claim_ceiling: str


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def payload_sha256(payload: dict[str, Any]) -> str:
    canonical = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), default=str
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def load_verified_duplicate_decision(
    *,
    review_csv: Path,
    summary_path: Path,
    decision_path: Path,
    receipt_path: Path,
) -> tuple[DuplicateReviewDecisionFile, DuplicateReviewReceipt]:
    """Verify a completed decision and reproduce its final receipt exactly."""

    return verify_duplicate_decision_bytes(
        review_csv=review_csv,
        summary_path=summary_path,
        decision_bytes=decision_path.read_bytes(),
        receipt_bytes=receipt_path.read_bytes(),
    )


def verify_duplicate_decision_bytes(
    *,
    review_csv: Path,
    summary_path: Path,
    decision_bytes: bytes,
    receipt_bytes: bytes,
) -> tuple[DuplicateReviewDecisionFile, DuplicateReviewReceipt]:
    receipt = DuplicateReviewReceipt.model_validate_json(receipt_bytes)
    decision, reproduced = _finalize_duplicate_review_snapshot(
        review_csv=review_csv,
        summary_path=summary_path,
        decision_bytes=decision_bytes,
        finalized_at_utc=receipt.finalized_at_utc,
    )
    if receipt != reproduced:
        raise ValueError("duplicate-review receipt does not match the bound decision")
    return decision, receipt


def build_refreeze_receipt(unsigned: dict[str, Any]) -> PostReviewRefreezeReceipt:
    return PostReviewRefreezeReceipt.model_validate(
        {**unsigned, "receipt_sha256": payload_sha256(unsigned)}
    )


def verify_reviewed_bundle(bundle: Path) -> PostReviewRefreezeReceipt:
    """Verify that the executable manifest is the one refrozen after review."""
    refreeze = PostReviewRefreezeReceipt.model_validate_json(
        (bundle / "POST_REVIEW_REFREEZE.json").read_bytes()
    )
    unsigned = refreeze.model_dump(mode="json", exclude={"receipt_sha256"})
    if payload_sha256(unsigned) != refreeze.receipt_sha256:
        raise ValueError("post-review refreeze receipt digest mismatch")
    bindings = {
        "manifest.csv": refreeze.output_manifest_sha256,
        "manifest_audit.json": refreeze.manifest_audit_sha256,
        "vision_eda/VISION_EDA.json": refreeze.vision_eda_sha256,
        "review/DUPLICATE_REVIEW_DECISION.json": refreeze.decision_file_sha256,
        "review/DUPLICATE_REVIEW_RECEIPT.json": refreeze.duplicate_review_receipt_sha256,
    }
    for relative, expected in bindings.items():
        if sha256_file(bundle / relative) != expected:
            raise ValueError(f"reviewed bundle hash mismatch: {relative}")
    decision = DuplicateReviewReceipt.model_validate_json(
        (bundle / "review/DUPLICATE_REVIEW_RECEIPT.json").read_bytes()
    )
    if decision.decision_file_sha256 != refreeze.decision_file_sha256:
        raise ValueError("review receipt and refreeze bind different decisions")
    eda = json.loads((bundle / "vision_eda/VISION_EDA.json").read_bytes())
    if (
        not isinstance(eda, dict)
        or eda.get("learnability_data_gate_passed") is not True
        or eda.get("manifest_sha256") != refreeze.output_manifest_sha256
    ):
        raise ValueError("vision EDA did not pass for the refrozen manifest")
    return refreeze


def validate_data_archive_destination(*, bundle_root: Path, output_path: Path) -> None:
    """Validate the archive destination before building or packaging the bundle."""
    if output_path.name != "HydroShield-segmentation-data.zip":
        raise ValueError("data archive must be named HydroShield-segmentation-data.zip")
    if output_path.resolve().is_relative_to(bundle_root.resolve()):
        raise ValueError("data archive must be outside the reviewed bundle")


def package_reviewed_bundle(
    *, bundle_root: Path, output_path: Path
) -> DataArchiveReceipt:
    """Package an already refrozen bundle without timestamps or source paths."""

    bundle_root = bundle_root.resolve()
    validate_data_archive_destination(bundle_root=bundle_root, output_path=output_path)
    required = (
        bundle_root / "manifest.csv",
        bundle_root / "POST_REVIEW_REFREEZE.json",
        bundle_root / "vision_eda/VISION_EDA.json",
    )
    missing = [str(path) for path in required if not path.is_file()]
    if missing:
        raise FileNotFoundError(f"reviewed bundle is incomplete: {missing}")
    if output_path.exists():
        raise FileExistsError(f"data archive already exists: {output_path}")
    symlinks = sorted(path for path in bundle_root.rglob("*") if path.is_symlink())
    if symlinks:
        raise ValueError(f"reviewed bundle cannot contain symlinks: {symlinks}")
    files = sorted(
        (path for path in bundle_root.rglob("*") if path.is_file()),
        key=lambda path: path.relative_to(bundle_root).as_posix(),
    )
    entries = [
        {
            "path": str(
                PurePosixPath("exploratory-bundle")
                / path.relative_to(bundle_root).as_posix()
            ),
            "sha256": sha256_file(path),
            "size_bytes": path.stat().st_size,
        }
        for path in files
    ]
    package_manifest = {
        "schema_version": 1,
        "dataset": "mastr1325",
        "study_class": "PUBLIC_VISION_FEASIBILITY",
        "file_count": len(entries),
        "files": entries,
    }
    manifest_bytes = (
        json.dumps(package_manifest, indent=2, sort_keys=True) + "\n"
    ).encode("utf-8")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = output_path.with_suffix(output_path.suffix + ".tmp")
    with ZipFile(temporary, "w", compression=ZIP_DEFLATED, compresslevel=9) as archive:
        for path, entry in zip(files, entries, strict=True):
            archive.writestr(_zip_info(entry["path"]), path.read_bytes())
        manifest_name = "exploratory-bundle/BUNDLE_PACKAGE_MANIFEST.json"
        archive.writestr(_zip_info(manifest_name), manifest_bytes)
    temporary.replace(output_path)
    return DataArchiveReceipt(
        archive_name="HydroShield-segmentation-data.zip",
        archive_sha256=sha256_file(output_path),
        file_count=len(entries),
        size_bytes=output_path.stat().st_size,
        bundle_manifest_path="exploratory-bundle/BUNDLE_PACKAGE_MANIFEST.json",
        claim_ceiling=(
            "Reviewed public-vision feasibility input only; no gradient, model "
            "quality, capture-independent generalization or deployment claim."
        ),
    )


def write_data_archive_receipt(
    receipt: DataArchiveReceipt, output_path: Path
) -> Path:
    """Persist the external archive receipt without replacing prior evidence."""

    if output_path.exists():
        raise FileExistsError(f"data archive receipt already exists: {output_path}")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(receipt.model_dump(mode="json"), indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return output_path


def _zip_info(path: str) -> ZipInfo:
    info = ZipInfo(path, FIXED_ZIP_TIMESTAMP)
    info.compress_type = ZIP_DEFLATED
    info.external_attr = 0o100644 << 16
    return info
