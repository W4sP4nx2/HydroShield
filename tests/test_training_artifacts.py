import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pytest

from hydroshield.evaluation.vision_preview import create_fixture, open_candidate
from hydroshield.reviewed_bundle import sha256_file

from hydroshield.training_artifacts import (
    TrainingArtifactManifest,
    TrainingContract,
    verify_training_artifact_manifest,
    write_training_artifact_manifest,
)


def _contract() -> TrainingContract:
    return TrainingContract(
        checkpoint="nvidia/segformer-b0-finetuned-ade-512-512",
        checkpoint_revision="a" * 40,
        image_size=512,
        batch_size=4,
        epochs=20,
        decoder_learning_rate=1e-4,
        encoder_learning_rate=1e-5,
        weight_decay=0.01,
        seed=20261126,
        mixed_precision_requested=True,
        gradient_accumulation_steps=4,
    )


def _inputs(tmp_path: Path) -> tuple[Path, Path, Path, Path, Path]:
    output = tmp_path / "run"
    checkpoint = output / "checkpoint"
    checkpoint.mkdir(parents=True)
    (checkpoint / "config.json").write_text('{"num_labels":2}\n')
    (checkpoint / "model.safetensors").write_bytes(b"fixture-weights")
    report = output / "training_report.json"
    report.write_text('{"test_role_status":"sealed_during_training"}\n')
    manifest = tmp_path / "manifest.csv"
    manifest.write_text("sample_id\nfixture\n")
    config = tmp_path / "training.yaml"
    config.write_text("version: 1\n")
    authorization = tmp_path / "RUN_AUTHORIZATION.json"
    authorization.write_text('{"authorized":true}\n')
    return output, report, manifest, config, authorization


def test_training_artifact_manifest_binds_weights_and_processing(tmp_path: Path) -> None:
    output, report, source, config, authorization = _inputs(tmp_path)
    path = write_training_artifact_manifest(
        output_dir=output,
        source_manifest_path=source,
        training_config_path=config,
        authorization_path=authorization,
        training_report_path=report,
        run_mode="train",
        training_contract=_contract(),
        test_role_status="sealed_during_training",
        claim_ceiling="fixture only",
        generated_at_utc=datetime(2026, 12, 3, tzinfo=timezone.utc),
    )
    receipt = TrainingArtifactManifest.model_validate_json(path.read_text())

    assert {item.artifact_id for item in receipt.artifacts} == {
        "model_config",
        "model_weights",
        "preprocessing_contract",
        "training_report",
    }
    assert receipt.preprocessing_contract.mask_interpolation == "nearest"
    assert receipt.preprocessing_contract.label_mapping == {
        "background": 0,
        "water": 1,
        "ignore": 255,
    }
    assert receipt.training_contract.loss == "cross_entropy_plus_soft_dice"
    assert receipt.release_permitted is False
    assert verify_training_artifact_manifest(receipt, output) is True


def test_training_artifact_manifest_detects_tampered_weights(tmp_path: Path) -> None:
    output, report, source, config, authorization = _inputs(tmp_path)
    path = write_training_artifact_manifest(
        output_dir=output,
        source_manifest_path=source,
        training_config_path=config,
        authorization_path=authorization,
        training_report_path=report,
        run_mode="overfit",
        training_contract=_contract(),
        test_role_status="not_applicable",
        claim_ceiling="overfit wiring only",
    )
    receipt = TrainingArtifactManifest.model_validate_json(path.read_text())
    (output / "checkpoint/model.safetensors").write_bytes(b"tampered")

    with pytest.raises(ValueError, match="integrity mismatch"):
        verify_training_artifact_manifest(receipt, output)


def test_preview_reports_only_metrics_bound_to_the_candidate(tmp_path: Path) -> None:
    output, report, source, config, authorization = _inputs(tmp_path)
    fixture, image, truth = create_fixture(output)
    path = write_training_artifact_manifest(
        output_dir=output,
        source_manifest_path=source,
        training_config_path=config,
        authorization_path=authorization,
        training_report_path=report,
        run_mode="train",
        training_contract=_contract(),
        test_role_status="sealed_during_training",
        claim_ceiling="fixture only",
        onnx_path=fixture.model_path,
    )
    segmenter, metrics = open_candidate(output)
    assert metrics is None
    frame = segmenter.inspect_frame(image)
    assert frame.water_mask.shape == truth.shape
    np.testing.assert_array_equal(frame.water_mask, frame.water_probability_map >= 0.5)
    assert frame.result == segmenter.analyze(image)
    assert frame.result.confidence is not None
    assert frame.result.confidence.conformal_status == "uncalibrated"
    assert frame.result.conformal_set == []

    locked_report = {
        "schema_version": 1,
        "status": "COMPLETE",
        "artifact_manifest_sha256": sha256_file(path),
        "checkpoint_sha256": sha256_file(output / "checkpoint/model.safetensors"),
        "manifest_sha256": sha256_file(source),
        "test_samples": 2,
        "test_groups": 1,
        "evaluation": {"summary": {
            "sample_count": 2,
            "pooled": {
                "water_iou": 0.82, "water_dice": 0.9,
                "water_precision": 0.92, "water_recall": 0.89,
            },
            "macro": {
                "mean_boundary_f1": 0.85,
                "mean_expected_calibration_error": 0.07,
                "mean_brier_score": 0.09,
            },
        }},
    }
    report_path = output / "locked_test_report.json"
    report_path.write_text(json.dumps(locked_report))
    _, metrics = open_candidate(output)
    assert metrics is not None
    assert metrics.test_samples == 2
    assert metrics.water_iou == 0.82
    assert metrics.model_sha256 == sha256_file(fixture.model_path)
    assert metrics.locked_report_sha256 == sha256_file(report_path)
    dossier = TrainingArtifactManifest.model_validate_json(path.read_bytes())
    assert metrics.training_receipt_generated_at_utc == dossier.generated_at_utc

    report_path.write_text(json.dumps(locked_report | {"checkpoint_sha256": "f" * 64}))
    with pytest.raises(ValueError, match="does not match this training dossier"):
        open_candidate(output)


def test_training_artifact_manifest_requires_safe_weights(tmp_path: Path) -> None:
    output, report, source, config, authorization = _inputs(tmp_path)
    (output / "checkpoint/model.safetensors").unlink()

    with pytest.raises(FileNotFoundError, match="model.safetensors"):
        write_training_artifact_manifest(
            output_dir=output,
            source_manifest_path=source,
            training_config_path=config,
            authorization_path=authorization,
            training_report_path=report,
            run_mode="train",
            training_contract=_contract(),
            test_role_status="sealed_during_training",
            claim_ceiling="fixture only",
        )
