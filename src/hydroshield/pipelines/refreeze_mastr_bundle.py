"""Apply an accountable duplicate decision and rebuild the public vision bundle."""

from __future__ import annotations

import json
import shutil
import tempfile
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from typing import Any

import pandas as pd

from hydroshield.data_contract import DataContract
from hydroshield.manifest import audit_manifest
from hydroshield.pipelines.build_vision_eda import build_vision_eda
from hydroshield.reviewed_bundle import (
    PostReviewRefreezeReceipt,
    build_refreeze_receipt,
    sha256_file,
    verify_duplicate_decision_bytes,
)


def refreeze_reviewed_bundle(
    *,
    base_bundle_root: Path,
    review_csv: Path,
    summary_path: Path,
    decision_path: Path,
    duplicate_review_receipt_path: Path,
    contract_path: Path,
    output_root: Path,
) -> PostReviewRefreezeReceipt:
    """Create a new bundle; never mutate the source or authorize training."""

    decision_bytes = decision_path.read_bytes()
    duplicate_receipt_bytes = duplicate_review_receipt_path.read_bytes()
    decision, duplicate_receipt = verify_duplicate_decision_bytes(
        review_csv=review_csv,
        summary_path=summary_path,
        decision_bytes=decision_bytes,
        receipt_bytes=duplicate_receipt_bytes,
    )
    source_manifest = base_bundle_root / "manifest.csv"
    if not source_manifest.is_file():
        raise FileNotFoundError(f"source manifest is missing: {source_manifest}")
    if output_root.exists():
        raise FileExistsError(f"refrozen bundle already exists: {output_root}")

    source_manifest_bytes = source_manifest.read_bytes()
    frame = pd.read_csv(BytesIO(source_manifest_bytes), dtype=str, keep_default_na=False)
    if frame.empty or frame["sample_id"].duplicated().any():
        raise ValueError("source manifest must contain unique sample IDs")
    reviewed_ids = {
        sample_id
        for item in decision.decisions
        for sample_id in (*item.kept_sample_ids, *item.excluded_sample_ids)
    }
    manifest_ids = set(frame["sample_id"].astype(str))
    missing_reviewed = sorted(reviewed_ids - manifest_ids)
    if missing_reviewed:
        raise ValueError(
            f"reviewed samples are missing from source manifest: {missing_reviewed}"
        )
    excluded_ids = sorted(
        sample_id
        for item in decision.decisions
        for sample_id in item.excluded_sample_ids
    )
    if len(excluded_ids) != duplicate_receipt.excluded_sample_count:
        raise ValueError("decision exclusions do not match duplicate-review receipt")
    filtered = frame.loc[~frame["sample_id"].isin(excluded_ids)].copy()
    split_counts = {
        str(key): int(value)
        for key, value in filtered["split"].value_counts().sort_index().items()
    }
    missing_splits = sorted({"train", "calibration", "test"} - set(split_counts))
    if missing_splits:
        raise ValueError(f"review exclusions removed required splits: {missing_splits}")

    output_root.parent.mkdir(parents=True, exist_ok=True)
    temporary = Path(
        tempfile.mkdtemp(prefix=f".{output_root.name}-", dir=output_root.parent)
    )
    try:
        _copy_rows(base_bundle_root, temporary, filtered)
        filtered.sort_values("sample_id").to_csv(temporary / "manifest.csv", index=False)
        _copy_support_files(base_bundle_root, temporary)
        review_root = temporary / "review"
        review_root.mkdir(parents=True)
        (review_root / "DUPLICATE_REVIEW_DECISION.json").write_bytes(decision_bytes)
        (review_root / "DUPLICATE_REVIEW_RECEIPT.json").write_bytes(duplicate_receipt_bytes)

        manifest_path = temporary / "manifest.csv"
        audit = audit_manifest(
            manifest_path,
            DataContract.from_yaml(contract_path),
            check_files=True,
            check_duplicates=True,
        )
        audit_payload = audit.to_dict()
        audit_path = temporary / "manifest_audit.json"
        audit_path.write_text(
            json.dumps(audit_payload, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        if not audit.ok:
            raise ValueError(f"post-review manifest audit failed: {audit_payload}")

        eda_root = temporary / "vision_eda"
        build_vision_eda(
            manifest_path=manifest_path,
            contract_path=contract_path,
            output_root=eda_root,
            overlays_per_split=3,
            image_size=512,
        )
        scope = _updated_scope(
            base_bundle_root=base_bundle_root,
            manifest_path=manifest_path,
            filtered=filtered,
            split_counts=split_counts,
            duplicate_receipt=duplicate_receipt.model_dump(mode="json"),
        )
        (temporary / "EXPERIMENT_SCOPE.json").write_text(
            json.dumps(scope, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        unsigned: dict[str, Any] = {
            "schema_version": 1,
            "study_class": "PUBLIC_VISION_FEASIBILITY",
            "dataset": "mastr1325",
            "source_manifest_sha256": sha256(source_manifest_bytes).hexdigest(),
            "source_sample_count": int(len(frame)),
            "decision_file_sha256": duplicate_receipt.decision_file_sha256,
            "duplicate_review_receipt_sha256": sha256(duplicate_receipt_bytes).hexdigest(),
            "excluded_sample_ids": tuple(excluded_ids),
            "output_manifest_sha256": sha256_file(manifest_path),
            "output_sample_count": int(len(filtered)),
            "split_counts": split_counts,
            "manifest_audit_sha256": sha256_file(audit_path),
            "vision_eda_sha256": sha256_file(eda_root / "VISION_EDA.json"),
            "evidence_bundle_refreeze_complete": True,
            "training_permitted": False,
            "next_action": (
                "Package this reviewed bundle, issue a new external Colab input "
                "registry, and verify the project, data and authorization hashes "
                "inside one live CUDA runtime before the ten-image overfit gate."
            ),
            "claim_ceiling": (
                "Reviewed public-vision learnability input only; duplicate review "
                "does not establish capture independence, target-site transfer, "
                "contamination detection, product value or climate impact."
            ),
        }
        receipt = build_refreeze_receipt(unsigned)
        (temporary / "POST_REVIEW_REFREEZE.json").write_text(
            json.dumps(receipt.model_dump(mode="json"), indent=2, sort_keys=True)
            + "\n",
            encoding="utf-8",
        )
        temporary.replace(output_root)
        return receipt
    finally:
        if temporary.exists():
            shutil.rmtree(temporary)


def _copy_rows(base: Path, target: Path, frame: pd.DataFrame) -> None:
    for row in frame.to_dict("records"):
        for path_key, hash_key in (
            ("file_path", "content_sha256"),
            ("mask_path", "mask_sha256"),
        ):
            relative = Path(str(row[path_key]))
            if relative.is_absolute() or ".." in relative.parts:
                raise ValueError(f"unsafe manifest path: {relative}")
            source = base / relative
            if not source.is_file() or sha256_file(source) != str(row[hash_key]):
                raise ValueError(f"source file is missing or changed: {source}")
            destination = target / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, destination)


def _copy_support_files(base: Path, target: Path) -> None:
    for name in ("SOURCE_RECEIPT.json", "DATA_READINESS.json"):
        source = base / name
        if not source.is_file():
            raise FileNotFoundError(f"source support receipt is missing: {source}")
        shutil.copy2(source, target / name)


def _updated_scope(
    *,
    base_bundle_root: Path,
    manifest_path: Path,
    filtered: pd.DataFrame,
    split_counts: dict[str, int],
    duplicate_receipt: dict[str, Any],
) -> dict[str, Any]:
    source_scope_path = base_bundle_root / "EXPERIMENT_SCOPE.json"
    source_scope = (
        json.loads(source_scope_path.read_text(encoding="utf-8"))
        if source_scope_path.is_file()
        else {}
    )
    blockers = [
        item
        for item in source_scope.get("source_blockers", [])
        if item != "identical_dhash_groups_require_manual_review"
    ]
    return {
        **source_scope,
        "dataset": "mastr1325",
        "evidence_tier": "exploratory_learnability",
        "generalization_claim_allowed": False,
        "capture_groups_available": False,
        "manifest_sha256": sha256_file(manifest_path),
        "sample_count": int(len(filtered)),
        "similarity_group_count": int(filtered["group_id"].nunique()),
        "split_counts": split_counts,
        "source_blockers": blockers,
        "human_duplicate_review_complete": True,
        "duplicate_review_receipt_sha256": duplicate_receipt["receipt_sha256"],
        "claim_ceiling": (
            "Pipeline learnability and engineering diagnostics only; calibration "
            "and test roles are not capture-independent generalization evidence."
        ),
    }
