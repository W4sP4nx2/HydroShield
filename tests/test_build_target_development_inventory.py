from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import onnx
from PIL import Image
import pytest

from hydroshield.evaluation.build_target_development_inventory import build_development_inventory
from hydroshield.evaluation.camera_fingerprints import native_rgb_sha256, serving_rgb_sha256
from hydroshield.evaluation.evaluate_target_camera import DevelopmentInventory
from hydroshield.evaluation.onnx_parity import compare_outputs
from hydroshield.evaluation.vision_preview import create_fixture
from hydroshield.manifest import read_manifest
from hydroshield.pipelines.refreeze_mastr_bundle import refreeze_reviewed_bundle
from hydroshield.reviewed_bundle import sha256_file
from hydroshield.training_artifacts import write_training_artifact_manifest
from test_refreeze_mastr_bundle import _fixture
from test_training_artifacts import _contract


CONFIGS = Path(__file__).parents[1] / "configs"


@pytest.fixture
def locked_run(tmp_path, request):
    paths = _fixture(tmp_path)
    reviewed = tmp_path / "reviewed"
    refreeze = refreeze_reviewed_bundle(
        base_bundle_root=paths["base"], review_csv=paths["review_csv"], summary_path=paths["summary"],
        decision_path=paths["decision"], duplicate_review_receipt_path=paths["receipt"],
        contract_path=CONFIGS / "data_contract.yaml", output_root=reviewed,
    )
    run = tmp_path / "run"
    checkpoint = run / "checkpoint"
    checkpoint.mkdir(parents=True)
    (checkpoint / "config.json").write_text("{}")
    weights = checkpoint / "model.safetensors"
    weights.write_bytes(b"generated checkpoint receipt fixture")
    authorization = tmp_path / "authorization.json"
    authorization.write_text("{}")
    train = run / "training_report.json"
    train.write_text(json.dumps({
        "mode": "warm_train", "manifest_sha256": refreeze.output_manifest_sha256,
        "post_review_refreeze_receipt_sha256": refreeze.receipt_sha256, "training_samples": 1,
        "training_sample_ids": ["0001"], "training_group_ids": ["similarity:dhash-001"],
        "validation_samples": 1, "test_samples": 1, "test_role_status": "sealed_during_training",
        "test_evaluation": None,
        "final_evaluation": {
            "summary": {"sample_count": 1},
            "samples": [{"sample_id": getattr(request, "param", "0003")}],
        },
    }))
    segmenter, _, _ = create_fixture(run)
    model = segmenter.model_path
    manifest = reviewed / "manifest.csv"
    dossier = write_training_artifact_manifest(
        output_dir=run, source_manifest_path=manifest, training_config_path=CONFIGS / "kaggle_train.yaml",
        authorization_path=authorization, training_report_path=train, run_mode="train",
        training_contract=_contract(), test_role_status="sealed_during_training",
        claim_ceiling="generated provenance fixture", onnx_path=model,
    )
    verification = run / "onnx_verification"
    verification.mkdir()
    compact = verification / "model_int16_weights.onnx"
    graph = onnx.load_model(model)
    graph.doc_string = "Distinct generated graph for the alternate variant binding test."
    onnx.save_model(graph, compact)
    calibration_row = next(row for row in read_manifest(manifest).itertuples() if row.split == "calibration")
    probe_input = verification / "benchmark_input.npy"
    np.save(probe_input, np.zeros((1, 3, 512, 512), dtype=np.float32), allow_pickle=False)
    outputs = {
        "logits": np.zeros((1, 2, 128, 128), dtype=np.float32),
        "embedding": np.zeros((1, 256), dtype=np.float32),
    }
    numeric_probe = compare_outputs(
        outputs, outputs, absolute_tolerance=1e-4, relative_tolerance=1e-3,
    ).to_dict()
    measured_probe = {
        "pixel_count": 16_384,
        "different_mask_pixels": 0,
        "mask_disagreement_fraction": 0.0,
        "output_parity": numeric_probe,
        "passed": True,
    }
    parity = verification / "report.json"
    parity.write_text(json.dumps({
        "schema_version": 1, "status": "PASS", "phase": "before_locked_test",
        "artifact_manifest_sha256": sha256_file(dossier),
        "checkpoint_sha256": sha256_file(weights),
        "source_manifest_sha256": sha256_file(manifest),
        "onnx_sha256": sha256_file(model),
        "claim_ceiling": "generated provenance fixture",
        "calibration_sample_count": 1,
        "mask_threshold": 0.5,
        "mask_disagreement_fraction_limit": 0.001,
        "reference_provider": "generated CPU reference",
        "candidate_provider": "generated CPU candidate",
        "benchmark_input_sha256": sha256_file(probe_input),
        "samples": [{
            "sample_id": calibration_row.sample_id,
            "group_id": calibration_row.group_id,
            "image_sha256": calibration_row.content_sha256,
            **measured_probe,
            "int16_export": measured_probe,
        }],
        "int16_export": {
            "status": "PASS", "file": compact.name, "model_bytes": compact.stat().st_size,
            "onnx_sha256": sha256_file(compact),
            "weight_storage": "int16_per_output_channel", "compute": "fp32",
            "converted_initializers": 1, "exclusive_size_limit_bytes": 8_000_000,
        },
        "release_permitted": False,
    }))
    evaluation = {
        "summary": {
            "sample_count": 1,
            "pooled": {"water_iou": 0.5, "water_dice": 0.6, "water_precision": 0.5, "water_recall": 0.6},
            "macro": {"mean_boundary_f1": 0.7, "mean_expected_calibration_error": None, "mean_brier_score": None},
        },
        "samples": [{"sample_id": "0004", "group_id": "similarity:singleton-0004"}],
    }
    lock = run / "locked_test_report.json"
    lock.write_text(json.dumps({
        "schema_version": 1, "status": "COMPLETE", "artifact_manifest_sha256": sha256_file(dossier),
        "checkpoint_sha256": sha256_file(weights), "manifest_sha256": refreeze.output_manifest_sha256,
        "onnx_verification_sha256": sha256_file(parity), "test_samples": 1, "test_groups": 1,
        "onnx_models": {"fp32": sha256_file(model), "int16_weights": sha256_file(compact)},
        "onnx_evaluations": {"fp32": evaluation, "int16_weights": evaluation},
    }))
    calibration = tmp_path / "serving-calibration.json"
    calibration.write_text(json.dumps({
        "schema_version": 1, "status": "frozen", "mask_threshold": 0.5, "conformal_qhat": 0.4,
    }))
    return SimpleNamespace(
        run=run, reviewed=reviewed, source=paths["base"], calibration=calibration,
        output=tmp_path / "inventory", manifest=manifest, refreeze=refreeze, lock=lock, parity=parity,
        models={"fp32": model, "int16_weights": compact},
    )


def _bind_parity(fixture, payload):
    fixture.parity.write_text(json.dumps(payload))
    locked = json.loads(fixture.lock.read_bytes())
    locked["onnx_verification_sha256"] = sha256_file(fixture.parity)
    fixture.lock.write_text(json.dumps(locked))


def _build(fixture, *, variant="fp32"):
    return build_development_inventory(
        fixture.run, fixture.reviewed, fixture.calibration, fixture.output, variant=variant,
    )


@pytest.mark.parametrize("variant", ["fp32", "int16_weights"])
def test_inventory_binds_every_reviewed_split_and_the_exact_selected_candidate(locked_run, variant):
    path = _build(locked_run, variant=variant)
    data = path.read_bytes()
    inventory = DevelopmentInventory.model_validate_json(data)
    assert inventory.schema_version == 2
    assert inventory.model_sha256 == sha256_file(locked_run.models[variant])
    assert inventory.calibration_sha256 == sha256_file(locked_run.calibration)
    rows = list(read_manifest(locked_run.manifest).itertuples(index=False))
    assert [frame.role for frame in inventory.frames] == ["train", "calibration", "development"]
    for frame, row in zip(inventory.frames, rows, strict=True):
        source = locked_run.reviewed / row.file_path
        with Image.open(source) as image:
            assert frame.native_rgb_sha256 == native_rgb_sha256(image.convert("RGB"))
        assert frame.serving_rgb_sha256 == serving_rgb_sha256(source.read_bytes())
        assert frame.frame_sha256 == row.content_sha256
        assert frame.duplicate_group_id == f"mastr1325:{row.group_id}"
        assert frame.event_id is None and frame.capture_sequence_id is None
    provenance = json.loads((path.parent / "development_inventory_provenance.json").read_bytes())
    assert provenance["source_split_counts"] == {"train": 1, "calibration": 1, "test": 1}
    assert provenance["inventory_role_counts"] == {"train": 1, "calibration": 1, "development": 1}
    assert provenance["development_inventory_sha256"] == sha256(data).hexdigest()
    assert provenance["pre_review_manifest_sha256"] == sha256_file(locked_run.source / "manifest.csv")
    assert provenance["reviewed_manifest_sha256"] == sha256_file(locked_run.manifest)
    assert provenance["locked_test_report_sha256"] == sha256_file(locked_run.lock)
    assert provenance["post_review_refreeze_receipt_sha256"] == locked_run.refreeze.receipt_sha256
    with pytest.raises(FileExistsError):
        _build(locked_run, variant=variant)


def test_rejects_a_changed_image_from_the_locked_public_test(locked_run):
    image = locked_run.reviewed / "images/0004.jpg"
    image.write_bytes(image.read_bytes() + b"changed")
    with pytest.raises(ValueError, match="manifest file SHA-256 mismatch"):
        _build(locked_run)
    assert not locked_run.output.exists()


def test_rejects_a_locked_result_for_the_wrong_public_test_member(locked_run):
    result = json.loads(locked_run.lock.read_bytes())
    result["onnx_evaluations"]["fp32"]["samples"][0]["sample_id"] = "0003"
    locked_run.lock.write_text(json.dumps(result))
    with pytest.raises(ValueError, match="sample IDs or groups disagree"):
        _build(locked_run)
    assert not locked_run.output.exists()


@pytest.mark.parametrize("locked_run", ["0004"], indirect=True)
def test_rejects_a_warm_run_for_the_wrong_calibration_member(locked_run):
    with pytest.raises(ValueError, match="calibration sample IDs disagree"):
        _build(locked_run)
    assert not locked_run.output.exists()


def test_rejects_an_incomplete_lock(locked_run):
    result = json.loads(locked_run.lock.read_bytes())
    result["status"] = "STARTED"
    locked_run.lock.write_text(json.dumps(result))
    with pytest.raises(ValueError, match="completed locked test"):
        _build(locked_run)


def test_rejects_a_serving_threshold_different_from_the_locked_one(locked_run):
    calibration = json.loads(locked_run.calibration.read_bytes())
    calibration["mask_threshold"] = 0.49
    locked_run.calibration.write_text(json.dumps(calibration))
    with pytest.raises(ValueError, match="calibration threshold differs"):
        _build(locked_run)


@pytest.mark.parametrize("field", ["checkpoint_sha256", "source_manifest_sha256"])
@pytest.mark.parametrize("present", [True, False], ids=["stale", "missing"])
def test_rejects_wrong_parity_lineage_even_when_locked_report_binds_its_digest(locked_run, field, present):
    parity = json.loads(locked_run.parity.read_bytes())
    if present:
        parity[field] = "f" * 64
    else:
        del parity[field]
    _bind_parity(locked_run, parity)

    with pytest.raises(ValueError, match="(?i)parity|verification|checkpoint|manifest"):
        _build(locked_run)
    assert not locked_run.output.exists()


@pytest.mark.parametrize("variant", ["fp32", "int16_weights"])
@pytest.mark.parametrize("present", [True, False], ids=["contradictory", "missing"])
def test_rejects_bad_numeric_parity_even_when_locked_report_binds_its_digest(locked_run, variant, present):
    parity = json.loads(locked_run.parity.read_bytes())
    frame = parity["samples"][0]
    probe = frame if variant == "fp32" else frame["int16_export"]
    if present:
        probe["output_parity"]["outputs"][0]["allclose"] = False
    else:
        del probe["output_parity"]
    _bind_parity(locked_run, parity)

    with pytest.raises(ValueError, match="(?i)parity|verification|probe"):
        _build(locked_run, variant=variant)
    assert not locked_run.output.exists()
