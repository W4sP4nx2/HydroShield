import json
from pathlib import Path

import pytest

from hydroshield.evaluation.camera_calibration_baselines import compare_calibration
from hydroshield.manifest import read_manifest
from hydroshield.pipelines.refreeze_mastr_bundle import refreeze_reviewed_bundle
from hydroshield.training_artifacts import write_training_artifact_manifest
from test_refreeze_mastr_bundle import _fixture
from test_training_artifacts import _contract

CONTRACT = Path("configs/data_contract.yaml")
CONFIG = Path("configs/kaggle_train.yaml")


@pytest.fixture
def reviewed_bundle(tmp_path):
    paths = _fixture(tmp_path)
    output = tmp_path / "reviewed-bundle"
    refreeze_reviewed_bundle(
        base_bundle_root=paths["base"],
        review_csv=paths["review_csv"],
        summary_path=paths["summary"],
        decision_path=paths["decision"],
        duplicate_review_receipt_path=paths["receipt"],
        contract_path=CONTRACT,
        output_root=output,
    )
    return output


def test_compares_only_reviewed_calibration_and_preserves_baseline_denominators(reviewed_bundle):
    manifest = read_manifest(reviewed_bundle / "manifest.csv")
    for _, row in manifest.loc[manifest["split"].ne("calibration")].iterrows():
        (reviewed_bundle / row["file_path"]).unlink()
        (reviewed_bundle / row["mask_path"]).unlink()
    result = compare_calibration(reviewed_bundle, CONTRACT, CONFIG)
    assert result["sample_ids"] == ["0003"]
    assert result["calibration_samples"] == result["calibration_groups"] == 1
    assert result["split"] == "calibration"
    assert result["candidate"] is None
    summaries = {name: data["summary"] for name, data in result["baselines"].items()}
    assert summaries["lower_half"]["pooled"]["water_iou"] == 1.0
    assert summaries["lower_half"]["macro"]["mean_boundary_f1"] == 1.0
    assert summaries["all_background"]["pooled"]["water_iou"] == 0.0
    assert summaries["all_water"]["pooled"]["water_iou"] == 0.5
    assert {summary["pooled"]["valid_pixels"] for summary in summaries.values()} == {512 * 384}
    for baseline in result["baselines"].values():
        assert baseline["target_boundary"]["sample_ids"] == ["0003"]
    assert result["baselines"]["lower_half"]["target_boundary"]["mean_boundary_f1"] == 1.0
    assert result["baselines"]["all_background"]["target_boundary"]["mean_boundary_f1"] == 0.0


def test_requires_refreeze_and_rejects_changed_calibration_mask(reviewed_bundle, tmp_path):
    with pytest.raises(FileNotFoundError, match="POST_REVIEW_REFREEZE"):
        compare_calibration(tmp_path / "base", CONTRACT, CONFIG)
    mask = reviewed_bundle / "masks" / "0003m.png"
    mask.write_bytes(mask.read_bytes() + b"changed")
    with pytest.raises(ValueError, match="calibration sample bytes do not match"):
        compare_calibration(reviewed_bundle, CONTRACT, CONFIG)


def test_candidate_comparison_requires_exact_reviewed_cohort(reviewed_bundle, tmp_path):
    expected = compare_calibration(reviewed_bundle, CONTRACT, CONFIG)
    candidate = tmp_path / "candidate"
    checkpoint = candidate / "checkpoint"
    checkpoint.mkdir(parents=True)
    (checkpoint / "config.json").write_text("{}\n")
    (checkpoint / "model.safetensors").write_bytes(b"synthetic dossier fixture")
    authorization = tmp_path / "fixture-authorization.json"
    authorization.write_text("{}\n")
    training_report = candidate / "training_report.json"
    summary = expected["baselines"]["lower_half"]["summary"]

    def write_dossier(sample):
        training_report.write_text(json.dumps({
            "mode": "warm_train",
            "lora_rank": 8,
            "data_contract_sha256": expected["data_contract_sha256"],
            "post_review_refreeze_receipt_sha256": expected["refreeze_receipt_sha256"],
            "test_role_status": "sealed_during_training",
            "test_evaluation": None,
            "final_evaluation": {"samples": [sample], "summary": summary},
        }))
        write_training_artifact_manifest(
            output_dir=candidate,
            source_manifest_path=reviewed_bundle / "manifest.csv",
            training_config_path=CONFIG,
            authorization_path=authorization,
            training_report_path=training_report,
            run_mode="train",
            training_contract=_contract(),
            test_role_status="sealed_during_training",
            claim_ceiling="fixture only",
        )

    candidate_row = {
        "sample_id": "0003",
        "valid_pixels": 512 * 384,
        "target_boundary_pixels": 1020,
        "predicted_boundary_pixels": 1020,
        "boundary_f1": 1.0,
    }
    write_dossier(candidate_row)
    result = compare_calibration(reviewed_bundle, CONTRACT, CONFIG, candidate_run=candidate)
    assert result["candidate"]["lora_rank"] == 8
    assert result["candidate"]["summary"]["pooled"]["water_iou"] == 1.0
    assert result["candidate"]["target_boundary"] == expected["baselines"]["lower_half"]["target_boundary"]
    assert result["baselines"]["all_water"]["candidate_minus_baseline"]["water_iou"] == 0.5
    assert result["baselines"]["lower_half"]["candidate_minus_baseline"]["mean_boundary_f1"] == 0.0
    assert result["baselines"]["all_water"]["candidate_minus_baseline"]["mean_target_boundary_f1"] == 1.0
    assert result["baselines"]["lower_half"]["candidate_minus_baseline"]["mean_target_boundary_f1"] == 0.0

    for incomplete_row in [
        {"sample_id": "0003"},
        {key: value for key, value in candidate_row.items() if key != "valid_pixels"},
    ]:
        write_dossier(incomplete_row)
        result = compare_calibration(reviewed_bundle, CONTRACT, CONFIG, candidate_run=candidate)
        assert result["candidate"]["target_boundary"] is None
        deltas = result["baselines"]["lower_half"]["candidate_minus_baseline"]
        assert deltas["mean_boundary_f1"] == 0.0
        assert deltas["mean_target_boundary_f1"] is None

    write_dossier(candidate_row | {"target_boundary_pixels": 0, "boundary_f1": 0.0})
    with pytest.raises(ValueError, match="reference boundary support does not match"):
        compare_calibration(reviewed_bundle, CONTRACT, CONFIG, candidate_run=candidate)

    write_dossier({"sample_id": "0004"})
    with pytest.raises(ValueError, match="does not match this reviewed calibration cohort"):
        compare_calibration(reviewed_bundle, CONTRACT, CONFIG, candidate_run=candidate)
