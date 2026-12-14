from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
import sys
from zipfile import ZipFile

import numpy as np
import pandas as pd
import pytest
from PIL import Image

from hydroshield.cli.refreeze_mastr_bundle import main as refreeze_cli
from hydroshield.duplicate_review import (
    build_duplicate_review_template,
    finalize_duplicate_review,
    write_duplicate_review_receipt,
)
from hydroshield.pipelines.refreeze_mastr_bundle import refreeze_reviewed_bundle
from hydroshield.reviewed_bundle import (
    package_reviewed_bundle,
    write_data_archive_receipt,
)


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _fixture(tmp_path: Path, *, recommendation_derived: bool = False) -> dict[str, Path]:
    base = tmp_path / "base"
    (base / "images").mkdir(parents=True)
    (base / "masks").mkdir()
    rows = []
    samples = (
        ("0001", "train", "similarity:dhash-001"),
        ("0002", "train", "similarity:dhash-001"),
        ("0003", "calibration", "similarity:singleton-0003"),
        ("0004", "test", "similarity:singleton-0004"),
    )
    for index, (sample_id, split, group_id) in enumerate(samples, start=1):
        rng = np.random.default_rng(index)
        image = rng.integers(0, 256, size=(24, 32, 3), dtype=np.uint8)
        mask = np.zeros((24, 32), dtype=np.uint8)
        mask[12:, :] = 1
        image_path = base / "images" / f"{sample_id}.jpg"
        mask_path = base / "masks" / f"{sample_id}m.png"
        Image.fromarray(image, "RGB").save(image_path)
        Image.fromarray(mask, "L").save(mask_path)
        rows.append(
            {
                "sample_id": sample_id,
                "manifest_version": "1",
                "modality": "image",
                "dataset": "mastr1325",
                "source_revision": "fixture-v1",
                "license_id": "CC-BY-4.0",
                "authorization_status": "public_data",
                "site_id": "publisher:fixture",
                "camera_id": "publisher:fixture-camera",
                "sequence_id": "not_available",
                "group_id": group_id,
                "condition_tags": "",
                "calibration_scale": "",
                "file_path": image_path.relative_to(base).as_posix(),
                "content_sha256": _sha(image_path),
                "mask_path": mask_path.relative_to(base).as_posix(),
                "mask_sha256": _sha(mask_path),
                "label_provenance": "fixture_human_annotation",
                "quality_status": "accepted",
                "split": split,
                "split_rationale": "fixture_similarity_guard",
            }
        )
    pd.DataFrame(rows).to_csv(base / "manifest.csv", index=False)
    (base / "SOURCE_RECEIPT.json").write_text(
        json.dumps({"dataset": "mastr1325", "source_revision": "fixture-v1"})
    )
    (base / "DATA_READINESS.json").write_text(
        json.dumps({"dataset": "mastr1325", "structural_audit_passed": True})
    )
    (base / "EXPERIMENT_SCOPE.json").write_text(
        json.dumps(
            {
                "dataset": "mastr1325",
                "source_blockers": [
                    "publisher_capture_group_metadata_not_available_in_archives",
                    "identical_dhash_groups_require_manual_review",
                ],
            }
        )
    )

    review = tmp_path / "review"
    (review / "contact_sheets").mkdir(parents=True)
    review_csv = review / "DUPLICATE_REVIEW.csv"
    review_csv.write_text(
        "group_id,sample_id,file_path,mask_path,dhash64\n"
        "dhash-001,0001,images/0001.jpg,masks/0001m.png,aaa\n"
        "dhash-001,0002,images/0002.jpg,masks/0002m.png,aaa\n"
    )
    Image.new("RGB", (8, 8), color="white").save(
        review / "contact_sheets/dhash-001.png"
    )
    summary = review / "DUPLICATE_REVIEW_SUMMARY.json"
    summary.write_text(
        json.dumps(
            {
                "dataset": "mastr1325",
                "group_count": 1,
                "sample_count": 2,
                "contact_sheets": ["contact_sheets/dhash-001.png"],
            }
        )
    )
    decision_payload = build_duplicate_review_template(
        review_csv=review_csv, summary_path=summary
    )
    decision_payload.update(
        {
            "reviewer_id": "accountable.reviewer@example.org",
            "reviewed_at_utc": "2026-12-03T00:00:00Z",
            "attestations": {
                "reviewed_every_contact_sheet": True,
                "decisions_are_human_not_ai": True,
                "understands_dhash_does_not_prove_capture_identity": True,
                "accepts_exploratory_no_generalization_claim_ceiling": True,
            },
        }
    )
    item = decision_payload["decisions"][0]
    item.update(
        {
            "action": "EXCLUDE_EXACT_DUPLICATES",
            "kept_sample_ids": ["0001"],
            "excluded_sample_ids": ["0002"],
            "reason": "Human review found sample 0002 visually redundant with 0001.",
        }
    )
    if recommendation_derived:
        decision_payload["recommendation_provenance"] = {
            "path": "synthetic-recommendation.json",
            "sha256": "a" * 64,
            "status": "ai_visual_recommendation_pending_human_acceptance",
            "authority": "NON_AUTHORITATIVE_AI_DRAFT",
        }
    decision = review / "decision.json"
    decision.write_text(json.dumps(decision_payload))
    receipt = finalize_duplicate_review(
        review_csv=review_csv,
        summary_path=summary,
        decision_path=decision,
        finalized_at_utc=datetime(2026, 12, 3, 0, 1, tzinfo=timezone.utc),
    )
    receipt_path = review / "receipt.json"
    write_duplicate_review_receipt(receipt, receipt_path)
    return {
        "base": base,
        "review_csv": review_csv,
        "summary": summary,
        "decision": decision,
        "receipt": receipt_path,
    }


def test_cli_rejects_invalid_archive_destination_before_committing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    paths = _fixture(tmp_path)
    bundle = tmp_path / "reviewed-bundle"
    archive = tmp_path / "HydroShield-segmentation-data.zip"
    receipt = tmp_path / "archive-receipt.json"
    args = [
        "hydroshield-refreeze-mastr-bundle",
        "--base-bundle", str(paths["base"]),
        "--review-csv", str(paths["review_csv"]),
        "--summary", str(paths["summary"]),
        "--decision", str(paths["decision"]),
        "--duplicate-review-receipt", str(paths["receipt"]),
        "--contract", "configs/data_contract.yaml",
        "--output-bundle", str(bundle),
        "--archive-receipt", str(receipt),
        "--output-archive",
    ]

    for invalid_path, reason in (
        (tmp_path / "wrong-name.zip", "data archive must be named"),
        (bundle / archive.name, "data archive must be outside"),
    ):
        monkeypatch.setattr(sys, "argv", [*args, str(invalid_path)])
        with pytest.raises(ValueError, match=reason):
            refreeze_cli()
        assert not bundle.exists()
        assert not receipt.exists()

    monkeypatch.setattr(sys, "argv", [*args, str(archive)])
    refreeze_cli()

    assert (bundle / "POST_REVIEW_REFREEZE.json").is_file()
    assert json.loads(receipt.read_text())["archive_sha256"] == _sha(archive)


@pytest.mark.parametrize("recommendation_derived", [False, True], ids=["template", "recommendation"])
def test_refreeze_applies_only_bound_human_exclusions_and_rebuilds(
    tmp_path: Path, recommendation_derived: bool
) -> None:
    paths = _fixture(tmp_path, recommendation_derived=recommendation_derived)
    output = tmp_path / "reviewed-bundle"
    receipt = refreeze_reviewed_bundle(
        base_bundle_root=paths["base"],
        review_csv=paths["review_csv"],
        summary_path=paths["summary"],
        decision_path=paths["decision"],
        duplicate_review_receipt_path=paths["receipt"],
        contract_path=Path("configs/data_contract.yaml"),
        output_root=output,
    )

    source = pd.read_csv(paths["base"] / "manifest.csv", dtype=str)
    result = pd.read_csv(output / "manifest.csv", dtype=str)
    assert len(source) == 4
    assert set(result["sample_id"]) == {"0001", "0003", "0004"}
    assert receipt.excluded_sample_ids == ("0002",)
    assert (output / "review/DUPLICATE_REVIEW_DECISION.json").read_bytes() == paths[
        "decision"
    ].read_bytes()
    assert receipt.output_sample_count == 3
    assert receipt.training_permitted is False
    assert (output / "vision_eda/VISION_EDA.json").is_file()
    scope = json.loads((output / "EXPERIMENT_SCOPE.json").read_text())
    assert scope["human_duplicate_review_complete"] is True
    assert "identical_dhash_groups_require_manual_review" not in scope["source_blockers"]

    from hydroshield.vision_handoff import _reviewed_receipt

    training = {
        "mode": "warm_train",
        "post_review_refreeze_receipt_sha256": receipt.receipt_sha256,
    }
    assert _reviewed_receipt(output, training, receipt.output_manifest_sha256) == receipt.receipt_sha256
    with pytest.raises(ValueError, match="reviewed dataset lineage"):
        _reviewed_receipt(None, training, receipt.output_manifest_sha256)
    with pytest.raises(ValueError, match="reviewed dataset lineage differ"):
        _reviewed_receipt(output, training, "0" * 64)
    with pytest.raises(ValueError, match="reviewed dataset lineage differ"):
        _reviewed_receipt(output, training | {"post_review_refreeze_receipt_sha256": "0" * 64},
                          receipt.output_manifest_sha256)

    first = package_reviewed_bundle(
        bundle_root=output,
        output_path=tmp_path / "HydroShield-segmentation-data.zip",
    )
    second = package_reviewed_bundle(
        bundle_root=output,
        output_path=tmp_path / "same/HydroShield-segmentation-data.zip",
    )
    assert first.archive_sha256 == second.archive_sha256
    archive_receipt = tmp_path / "HydroShield-segmentation-data.receipt.json"
    write_data_archive_receipt(first, archive_receipt)
    assert json.loads(archive_receipt.read_text())["training_permitted"] is False
    with pytest.raises(FileExistsError):
        write_data_archive_receipt(first, archive_receipt)
    with ZipFile(tmp_path / "HydroShield-segmentation-data.zip") as archive:
        names = set(archive.namelist())
    assert "exploratory-bundle/images/0002.jpg" not in names
    assert "exploratory-bundle/review/DUPLICATE_REVIEW_RECEIPT.json" in names
    assert "exploratory-bundle/BUNDLE_PACKAGE_MANIFEST.json" in names

    with pytest.raises(ValueError, match="outside the reviewed bundle"):
        package_reviewed_bundle(
            bundle_root=output,
            output_path=output / "HydroShield-segmentation-data.zip",
        )


def test_package_rejects_symlinked_bundle_content(tmp_path: Path) -> None:
    paths = _fixture(tmp_path)
    output = tmp_path / "reviewed-bundle"
    refreeze_reviewed_bundle(
        base_bundle_root=paths["base"],
        review_csv=paths["review_csv"],
        summary_path=paths["summary"],
        decision_path=paths["decision"],
        duplicate_review_receipt_path=paths["receipt"],
        contract_path=Path("configs/data_contract.yaml"),
        output_root=output,
    )
    (output / "unexpected-link").symlink_to(output / "manifest.csv")

    with pytest.raises(ValueError, match="cannot contain symlinks"):
        package_reviewed_bundle(
            bundle_root=output,
            output_path=tmp_path / "HydroShield-segmentation-data.zip",
        )


def test_refreeze_rejects_decision_changed_after_receipt(tmp_path: Path) -> None:
    paths = _fixture(tmp_path)
    payload = json.loads(paths["decision"].read_text())
    payload["decisions"][0]["reason"] = "Changed after the accountable receipt was issued."
    paths["decision"].write_text(json.dumps(payload))

    with pytest.raises(ValueError, match="does not match the bound decision"):
        refreeze_reviewed_bundle(
            base_bundle_root=paths["base"],
            review_csv=paths["review_csv"],
            summary_path=paths["summary"],
            decision_path=paths["decision"],
            duplicate_review_receipt_path=paths["receipt"],
            contract_path=Path("configs/data_contract.yaml"),
            output_root=tmp_path / "must-not-exist",
        )
    assert not (tmp_path / "must-not-exist").exists()


def test_refreeze_publishes_the_verified_decision_if_the_source_changes_during_copy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from hydroshield.pipelines import refreeze_mastr_bundle as pipeline
    from hydroshield.reviewed_bundle import verify_reviewed_bundle

    paths = _fixture(tmp_path)
    approved = paths["decision"].read_bytes()
    replacement = json.loads(approved)
    replacement["decisions"][0].update(
        kept_sample_ids=["0002"],
        excluded_sample_ids=["0001"],
        reason="Synthetic alternate decision with the same number of exclusions.",
    )
    original_copy_rows = pipeline._copy_rows

    def copy_then_update_source(*args, **kwargs):
        original_copy_rows(*args, **kwargs)
        paths["decision"].write_text(json.dumps(replacement), encoding="utf-8")

    monkeypatch.setattr(pipeline, "_copy_rows", copy_then_update_source)
    output = tmp_path / "reviewed-bundle"
    receipt = refreeze_reviewed_bundle(
        base_bundle_root=paths["base"],
        review_csv=paths["review_csv"],
        summary_path=paths["summary"],
        decision_path=paths["decision"],
        duplicate_review_receipt_path=paths["receipt"],
        contract_path=Path("configs/data_contract.yaml"),
        output_root=output,
    )

    assert paths["decision"].read_bytes() != approved
    assert receipt.excluded_sample_ids == ("0002",)
    assert (output / "review/DUPLICATE_REVIEW_DECISION.json").read_bytes() == approved
    assert verify_reviewed_bundle(output) == receipt
