"""Materialize a leakage-reduced exploratory MaSTr1325 training bundle.

This builder enables a learnability experiment while preserving the claim
ceiling: its dHash groups are similarity guards, not capture-sequence evidence.
The resulting calibration and test roles must not be reported as independent
generalization results.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
from pathlib import Path
from typing import Any

import pandas as pd

from hydroshield.data_contract import DataContract
from hydroshield.manifest import audit_manifest

EVIDENCE_TIER = "exploratory_learnability"
SPLIT_RATIONALE = "exploratory_similarity_guard_not_capture_independent"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _similarity_groups(
    inventory: pd.DataFrame,
    identical_dhash_groups: list[list[str]],
) -> dict[str, str]:
    sample_ids = set(inventory["sample_id"].astype(str))
    sample_to_group: dict[str, str] = {}
    for index, members in enumerate(identical_dhash_groups, start=1):
        group_id = f"dhash-{index:03d}"
        for sample_id in members:
            if sample_id not in sample_ids:
                raise ValueError(f"dHash group references missing sample {sample_id!r}")
            if sample_id in sample_to_group:
                raise ValueError(f"sample occurs in multiple dHash groups: {sample_id!r}")
            sample_to_group[sample_id] = group_id
    for sample_id in sample_ids:
        sample_to_group.setdefault(sample_id, f"singleton-{sample_id}")
    return sample_to_group


def _assign_splits(group_ids: set[str], seed: int) -> dict[str, str]:
    if len(group_ids) < 3:
        raise ValueError("exploratory split requires at least three similarity groups")
    ordered = sorted(
        group_ids,
        key=lambda group_id: hashlib.sha256(
            f"{seed}:{group_id}".encode("utf-8")
        ).hexdigest(),
    )
    test_groups = max(1, round(len(ordered) * 0.1))
    calibration_groups = max(1, round(len(ordered) * 0.1))
    if test_groups + calibration_groups >= len(ordered):
        test_groups = calibration_groups = 1
    assignment: dict[str, str] = {}
    for group_id in ordered[:test_groups]:
        assignment[group_id] = "test"
    for group_id in ordered[test_groups : test_groups + calibration_groups]:
        assignment[group_id] = "calibration"
    for group_id in ordered[test_groups + calibration_groups :]:
        assignment[group_id] = "train"
    return assignment


def _copy_verified(source: Path, target: Path, expected_sha256: str) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.is_file() and _sha256(target) == expected_sha256:
        return
    shutil.copy2(source, target)
    if _sha256(target) != expected_sha256:
        raise OSError(f"copied file hash mismatch: {target}")


def build_exploratory_bundle(
    *,
    bundle_root: Path,
    audit_root: Path,
    output_root: Path,
    contract_path: Path,
    seed: int = 20261126,
) -> dict[str, Any]:
    readiness = json.loads((audit_root / "DATA_READINESS.json").read_text())
    receipt = json.loads((audit_root / "SOURCE_RECEIPT.json").read_text())
    if readiness.get("structural_audit_passed") is not True:
        raise ValueError("MaSTr structural audit has not passed")
    inventory = pd.read_csv(
        audit_root / "sample_inventory.csv", dtype=str, keep_default_na=False
    )
    sample_to_group = _similarity_groups(
        inventory,
        readiness.get("identical_dhash_image_groups", []),
    )
    group_to_split = _assign_splits(set(sample_to_group.values()), seed)

    rows: list[dict[str, str]] = []
    for source_row in inventory.itertuples(index=False):
        sample_id = str(source_row.sample_id)
        group_id = sample_to_group[sample_id]
        image_source = bundle_root / str(source_row.file_path)
        mask_source = bundle_root / str(source_row.mask_path)
        image_target = output_root / str(source_row.file_path)
        mask_target = output_root / str(source_row.mask_path)
        _copy_verified(image_source, image_target, str(source_row.content_sha256))
        _copy_verified(mask_source, mask_target, str(source_row.mask_sha256))
        rows.append(
            {
                "sample_id": sample_id,
                "manifest_version": "1",
                "modality": "image",
                "dataset": "mastr1325",
                "source_revision": str(receipt["source_revision"]),
                "license_id": str(receipt["license_id"]),
                "authorization_status": str(receipt["authorization_status"]),
                "site_id": "publisher:gulf_of_koper",
                "camera_id": "publisher:usv_stereo_system",
                "sequence_id": "not_available",
                "group_id": f"similarity:{group_id}",
                "condition_tags": "",
                "calibration_scale": "",
                "file_path": str(source_row.file_path),
                "content_sha256": str(source_row.content_sha256),
                "mask_path": str(source_row.mask_path),
                "mask_sha256": str(source_row.mask_sha256),
                "label_provenance": "publisher_human_annotation_expert_verified",
                "quality_status": str(source_row.quality_status),
                "split": group_to_split[group_id],
                "split_rationale": SPLIT_RATIONALE,
            }
        )

    output_root.mkdir(parents=True, exist_ok=True)
    manifest_path = output_root / "manifest.csv"
    frame = pd.DataFrame(rows).sort_values("sample_id")
    frame.to_csv(manifest_path, index=False)
    shutil.copy2(audit_root / "SOURCE_RECEIPT.json", output_root)
    shutil.copy2(audit_root / "DATA_READINESS.json", output_root)

    audit = audit_manifest(
        manifest_path,
        DataContract.from_yaml(contract_path),
        check_files=True,
        check_duplicates=True,
    )
    audit_payload = audit.to_dict()
    (output_root / "manifest_audit.json").write_text(
        json.dumps(audit_payload, indent=2, sort_keys=True) + "\n"
    )
    if not audit.ok:
        raise ValueError(f"exploratory manifest audit failed: {audit_payload}")

    split_counts = {
        str(key): int(value) for key, value in frame["split"].value_counts().items()
    }
    scope = {
        "dataset": "mastr1325",
        "evidence_tier": EVIDENCE_TIER,
        "generalization_claim_allowed": False,
        "capture_groups_available": False,
        "split_rationale": SPLIT_RATIONALE,
        "seed": seed,
        "manifest_sha256": _sha256(manifest_path),
        "sample_count": len(frame),
        "similarity_group_count": len(group_to_split),
        "split_counts": split_counts,
        "source_blockers": readiness.get("blockers", []),
        "claim_ceiling": (
            "Pipeline learnability and engineering diagnostics only; calibration "
            "and test roles are not capture-independent generalization evidence."
        ),
    }
    (output_root / "EXPERIMENT_SCOPE.json").write_text(
        json.dumps(scope, indent=2, sort_keys=True) + "\n"
    )
    return scope


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle-root", type=Path, required=True)
    parser.add_argument("--audit-root", type=Path, required=True)
    parser.add_argument("--output-root", type=Path, required=True)
    parser.add_argument("--contract", type=Path, required=True)
    parser.add_argument("--seed", type=int, default=20261126)
    args = parser.parse_args()
    scope = build_exploratory_bundle(
        bundle_root=args.bundle_root,
        audit_root=args.audit_root,
        output_root=args.output_root,
        contract_path=args.contract,
        seed=args.seed,
    )
    print(json.dumps(scope, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
