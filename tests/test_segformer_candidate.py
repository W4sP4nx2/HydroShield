from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import threading
from zipfile import ZipFile

import numpy as np
import pandas as pd
import pytest
import torch
import yaml
from PIL import Image

from hydroshield.evaluation.vision_preview import open_candidate
from hydroshield.pipelines.evaluate_segformer_candidate import evaluate_candidate
from hydroshield.pipelines.train_segformer_mvp import SegformerEdgeExport, export_fixed_onnx
from hydroshield.pipelines.verify_segformer_export import verify_export
from hydroshield.training_artifacts import TrainingContract, write_training_artifact_manifest


ROOT = Path(__file__).parents[1]


def test_onnx_export_stays_self_contained_after_copy(tmp_path: Path) -> None:
    import onnx
    import onnxruntime
    from transformers import SegformerConfig, SegformerForSemanticSegmentation

    torch.manual_seed(42)
    model = SegformerForSemanticSegmentation(SegformerConfig(num_labels=2)).eval()
    artifact = tmp_path / "export" / "model.onnx"
    export_fixed_onnx(model, artifact, image_size=64)
    portable = tmp_path / "portable.onnx"
    artifact.rename(portable)
    assert list(artifact.parent.iterdir()) == []
    onnx.checker.check_model(str(portable))
    graph = onnx.load(portable, load_external_data=False)
    assert [(item.domain, item.version) for item in graph.opset_import] == [("", 18)]
    settings = onnxruntime.SessionOptions()
    settings.intra_op_num_threads = 1
    session = onnxruntime.InferenceSession(
        str(portable), settings, providers=["CPUExecutionProvider"]
    )
    inputs = torch.randn((1, 3, 64, 64))
    with torch.inference_mode():
        reference = SegformerEdgeExport(model)(inputs)
    actual = session.run(["logits", "embedding"], {"pixel_values": inputs.numpy()})
    for expected, candidate in zip(reference, actual, strict=True):
        np.testing.assert_allclose(expected.numpy(), candidate, atol=1e-5, rtol=0)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write_candidate_fixture(
    tmp_path: Path, *, export_onnx: bool, calibration_alias: bool = False,
):
    from transformers import SegformerConfig, SegformerForSemanticSegmentation

    run = tmp_path / "run"
    torch.manual_seed(20261203)
    model = SegformerForSemanticSegmentation(
        SegformerConfig(num_labels=2, id2label={0: "background", 1: "water"})
    )
    model.save_pretrained(run / "checkpoint", safe_serialization=True)
    onnx = run / "model_fp32.onnx" if export_onnx else None
    if onnx is not None:
        export_fixed_onnx(model, onnx, image_size=64)
    manifest = tmp_path / "manifest.csv"
    rows = []
    for role, seed in (("train", 11), ("calibration", 29), ("test", 51)):
        image_path = tmp_path / f"{role}.png"
        mask_path = tmp_path / f"{role}-mask.png"
        generator = np.random.default_rng(seed)
        height, width = (48, 80) if role == "test" else (64, 64)
        Image.fromarray(generator.integers(32, 224, (height, width, 3), dtype=np.uint8)).save(image_path)
        mask = generator.integers(0, 2, (height, width), dtype=np.uint8)
        if role == "test":
            mask[:, :3] = 255
        Image.fromarray(mask).save(mask_path)
        rows.append(
            {
                "manifest_version": "1",
                "sample_id": role,
                "modality": "image",
                "dataset": "binary",
                "source_revision": "fixture",
                "license_id": "test-only",
                "authorization_status": "synthetic_fixture",
                "site_id": role,
                "camera_id": role,
                "sequence_id": role,
                "group_id": role,
                "condition_tags": "fixture",
                "file_path": image_path.name,
                "mask_path": mask_path.name,
                "content_sha256": sha256(image_path),
                "mask_sha256": sha256(mask_path),
                "label_provenance": "synthetic_test_mask",
                "quality_status": "accepted",
                "split": role,
                "split_rationale": f"fixture_{role}",
            }
        )
    if calibration_alias:
        calibration_image = tmp_path / "calibration-alias.png"
        calibration_image.symlink_to(tmp_path / "test.png")
        rows[1]["file_path"] = calibration_image.name
    pd.DataFrame(rows).to_csv(manifest, index=False)
    config = tmp_path / "training.yaml"
    training_config = yaml.safe_load((ROOT / "configs" / "kaggle_train.yaml").read_text())
    training_config["training"].update(image_size=64, num_workers=0)
    config.write_text(yaml.safe_dump(training_config))
    contract = ROOT / "configs" / "data_contract.yaml"
    authorization = tmp_path / "authorization.json"
    authorization.write_text("{}")
    training_report = run / "training_report.json"
    training_report.write_text(
        json.dumps(
            {
                "data_contract_sha256": sha256(contract),
                "gate_checks": {"finite_nonzero_gradients": True},
                "test_samples": 1,
            }
        )
    )
    write_training_artifact_manifest(
        output_dir=run,
        source_manifest_path=manifest,
        training_config_path=config,
        authorization_path=authorization,
        training_report_path=training_report,
        run_mode="train",
        training_contract=TrainingContract(
            checkpoint="fixture",
            checkpoint_revision="a" * 40,
            image_size=64,
            batch_size=1,
            epochs=1,
            decoder_learning_rate=1e-4,
            encoder_learning_rate=1e-5,
            weight_decay=0,
            seed=42,
            mixed_precision_requested=False,
            gradient_accumulation_steps=1,
        ),
        test_role_status="sealed_during_training",
        claim_ceiling="fixture only",
        onnx_path=onnx,
    )
    return run, manifest, contract, config, authorization, model


def _watch_test_asset_reads(tmp_path, monkeypatch, report):
    from hydroshield import manifest as manifest_module

    reads = []
    test_assets = {tmp_path / "test.png", tmp_path / "test-mask.png"}
    hash_file = manifest_module._file_sha256

    def observe(path):
        if path in test_assets:
            status = json.loads(report.read_bytes())["status"] if report.exists() else None
            reads.append((threading.get_ident(), path, status))
        return hash_file(path)

    monkeypatch.setattr(manifest_module, "_file_sha256", observe)
    return reads


def test_asset_audit_failure_consumes_reserved_attempt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    run, manifest, contract, config, authorization, _ = _write_candidate_fixture(
        tmp_path, export_onnx=False,
    )
    report = run / "locked_test_report.json"
    reads = _watch_test_asset_reads(tmp_path, monkeypatch, report)
    Image.new("L", (80, 48), 1).save(tmp_path / "test-mask.png")

    with pytest.raises(ValueError, match="locked test manifest audit failed"):
        evaluate_candidate(run, manifest, contract, config, authorization, device_name="cpu")

    assert reads
    assert {status for _, _, status in reads} == {"STARTED"}
    assert json.loads(report.read_bytes())["status"] == "STARTED"
    first_reads = list(reads)
    with pytest.raises(FileExistsError):
        evaluate_candidate(run, manifest, contract, config, authorization, device_name="cpu")
    assert reads == first_reads


def test_only_reservation_winner_opens_test_assets(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from hydroshield.pipelines import evaluate_segformer_candidate as pipeline

    run, manifest, contract, config, authorization, _ = _write_candidate_fixture(
        tmp_path, export_onnx=False,
    )
    report = run / "locked_test_report.json"
    reads = _watch_test_asset_reads(tmp_path, monkeypatch, report)
    both_preflight = threading.Barrier(2, timeout=10)
    read_dossier = pipeline.read_warm_dossier

    def start_together(*args):
        both_preflight.wait()
        return read_dossier(*args)

    monkeypatch.setattr(pipeline, "read_warm_dossier", start_together)
    with ThreadPoolExecutor(max_workers=2) as pool:
        attempts = [
            pool.submit(evaluate_candidate, run, manifest, contract, config, authorization, device_name="cpu")
            for _ in range(2)
        ]
        errors = [attempt.exception(timeout=40) for attempt in attempts]

    assert errors.count(None) == 1, errors
    assert sum(isinstance(error, FileExistsError) for error in errors) == 1
    assert len({thread for thread, _, _ in reads}) == 1
    assert {status for _, _, status in reads} == {"STARTED"}
    assert json.loads(report.read_bytes())["status"] == "COMPLETE"


def test_parity_rejects_calibration_alias_before_reading_a_test_asset(tmp_path, monkeypatch):
    from hydroshield.pipelines import verify_segformer_export as pipeline

    run, manifest, *_ = _write_candidate_fixture(
        tmp_path, export_onnx=True, calibration_alias=True,
    )
    read_verified_file = pipeline.read_verified_manifest_file

    def only_manifest(path, digest):
        assert path == manifest, "parity opened an image before checking calibration scope"
        return read_verified_file(path, digest)

    monkeypatch.setattr(pipeline, "read_verified_manifest_file", only_manifest)
    with pytest.raises(ValueError, match="calibration asset scope check failed"):
        verify_export(run, manifest)
    assert not (run / "onnx_verification").exists()


@pytest.mark.parametrize(
    "drift", ["none", "test-mask", "checkpoint", "parity-config", "parity-onnx"],
)
def test_locked_test_binds_contract_and_runs_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, drift: str,
    capsys: pytest.CaptureFixture[str],
) -> None:
    run, manifest, contract, config, authorization, model = _write_candidate_fixture(
        tmp_path, export_onnx=True,
    )
    onnx = run / "model_fp32.onnx"
    altered_contract = tmp_path / "different-contract.yaml"
    altered_contract.write_text(contract.read_text() + "\n")
    with pytest.raises(ValueError, match="data contract hash"):
        evaluate_candidate(run, manifest, altered_contract, config, authorization, device_name="cpu")
    with pytest.raises(ValueError, match="differs from the frozen source manifest"):
        verify_export(run, altered_contract)
    if drift == "checkpoint":
        from hydroshield.pipelines import evaluate_segformer_candidate as pipeline

        _, passed = verify_export(run, manifest)
        assert passed
        audit = pipeline.validate_manifest_frame
        with torch.no_grad():
            model.decode_head.classifier.bias.add_(10 * torch.tensor([-1, 1]))
        alternate = tmp_path / "alternate-checkpoint"
        model.save_pretrained(alternate, safe_serialization=True)

        def swap_checkpoint_after_dossier_validation(*args, **kwargs):
            result = audit(*args, **kwargs)
            weights = run / "checkpoint" / "model.safetensors"
            weights.write_bytes((alternate / weights.name).read_bytes())
            return result

        monkeypatch.setattr(
            pipeline, "validate_manifest_frame", swap_checkpoint_after_dossier_validation,
        )
        with pytest.raises(ValueError, match="artifact integrity mismatch: .*model.safetensors"):
            evaluate_candidate(run, manifest, contract, config, authorization, device_name="cpu")
        assert not (run / "locked_test_report.json").exists()
        return
    if drift in {"parity-config", "parity-onnx"}:
        from hydroshield.pipelines import verify_segformer_export as pipeline

        original_read_manifest = pipeline.read_manifest

        def change_parity_input_after_dossier_validation(*args, **kwargs):
            import onnx as onnx_library

            frame = original_read_manifest(*args, **kwargs)
            if drift == "parity-config":
                checkpoint_config = run / "checkpoint" / "config.json"
                configuration = json.loads(checkpoint_config.read_bytes())
                configuration["_name_or_path"] = "changed-after-dossier-validation"
                checkpoint_config.write_text(json.dumps(configuration), encoding="utf-8")
            else:
                graph = onnx_library.load(onnx)
                graph.doc_string = "changed after dossier validation"
                onnx_library.save(graph, onnx)
            return frame

        changed_file = "config.json" if drift == "parity-config" else "model_fp32.onnx"
        monkeypatch.setattr(pipeline, "read_manifest", change_parity_input_after_dossier_validation)
        with pytest.raises(ValueError, match=f"artifact integrity mismatch: .*{changed_file}"):
            verify_export(run, manifest)
        assert not (run / "onnx_verification").exists()
        return
    if drift == "test-mask":
        from hydroshield.pipelines import evaluate_segformer_candidate as pipeline

        evaluate = pipeline.evaluate_model

        def alter_mask_then_score(*args, **kwargs):
            Image.new("L", (80, 48), 1).save(tmp_path / "test-mask.png")
            return evaluate(*args, **kwargs)

        monkeypatch.setattr(pipeline, "evaluate_model", alter_mask_then_score)
        with pytest.raises(ValueError, match="manifest file SHA-256 mismatch: .*test-mask.png"):
            evaluate_candidate(run, manifest, contract, config, authorization, device_name="cpu")
        started = json.loads((run / "locked_test_report.json").read_bytes())
        assert started["status"] == "STARTED"
        assert started["onnx_baseline_protocol"]["image_grid"] == "original"
        assert "onnx_baselines" not in started
        with pytest.raises(FileExistsError):
            evaluate_candidate(run, manifest, contract, config, authorization, device_name="cpu")
        return
    path = evaluate_candidate(run, manifest, contract, config, authorization, device_name="cpu")
    original = path.read_bytes()
    report = json.loads(original)
    assert report["status"] == "COMPLETE"
    assert [sample["sample_id"] for sample in report["evaluation"]["samples"]] == ["test"]
    assert report["generalization_claim_allowed"] is False
    with pytest.raises(FileExistsError):
        evaluate_candidate(run, manifest, contract, config, authorization, device_name="cpu")
    assert path.read_bytes() == original

    verification_path = run / "onnx_verification/report.json"
    verification = json.loads(verification_path.read_bytes())
    assert verification["status"] == "PASS"
    assert verification["release_permitted"] is False
    assert verification["onnx_sha256"] == sha256(onnx)
    assert verification["phase"] == "before_locked_test"
    assert report["onnx_verification_sha256"] == sha256(verification_path)
    assert report["onnx_models"]["fp32"] == sha256(onnx)
    assert report["onnx_models"]["fp16_weights"] == verification["compact_export"]["onnx_sha256"]
    assert report["onnx_models"]["int16_weights"] == verification["int16_export"]["onnx_sha256"]
    assert verification["int16_export"]["weight_storage"] == "int16_per_output_channel"
    for variant, evaluated in report["onnx_evaluations"].items():
        assert evaluated["summary"]["sample_count"] == 1
        assert [row["sample_id"] for row in evaluated["samples"]] == ["test"]
        _, aggregate = open_candidate(run, variant=variant)
        assert aggregate is not None
        assert aggregate.evaluation_scope == "public_camera_grouped_onnx_test"
        assert aggregate.model_sha256 == report["onnx_models"][variant]
        assert aggregate.water_iou == evaluated["summary"]["pooled"]["water_iou"]
    assert set(report["onnx_evaluations"]) == {"fp32", "fp16_weights", "int16_weights"}
    assert report["onnx_baseline_protocol"]["image_grid"] == "original"
    assert set(report["onnx_baselines"]) == {"all_background", "all_water", "lower_half", "blue_dominance"}
    with Image.open(tmp_path / "test-mask.png") as image:
        truth = np.asarray(image)
    withheld_pixels = int(np.count_nonzero(truth != 255))
    assert withheld_pixels == 48 * 77
    for baseline in report["onnx_baselines"].values():
        assert [sample["sample_id"] for sample in baseline["samples"]] == ["test"]
        assert baseline["samples"][0]["group_id"] == "test"
        assert baseline["summary"]["pooled"]["valid_pixels"] == withheld_pixels
    lower_half = report["onnx_baselines"]["lower_half"]["summary"]["pooled"]
    assert lower_half["true_positive"] == int(np.count_nonzero(truth[24:] == 1))
    assert lower_half["false_positive"] == int(np.count_nonzero(truth[24:] == 0))
    for variant, deltas in report["onnx_baseline_deltas"].items():
        candidate_iou = report["onnx_evaluations"][variant]["summary"]["pooled"]["water_iou"]
        assert deltas["lower_half"]["water_iou"] == pytest.approx(candidate_iou - lower_half["water_iou"])

    assert verification["benchmark_input_sha256"] == sha256(
        verification_path.with_name("benchmark_input.npy")
    )
    assert [item["sample_id"] for item in verification["samples"]] == ["calibration"]
    assert verification["samples"][0]["different_mask_pixels"] == 0

    from hydroshield.evaluation.benchmark_onnx import benchmark_candidate
    from hydroshield.vision_handoff import build_handoff, main as handoff_main, stage_handoff, verify_handoff

    variant = "int16_weights"
    runtime = benchmark_candidate(run, variant=variant, warmups=1, runs=20, threads=1)
    assert runtime["image_size"] == 64
    runtime_file = tmp_path / "candidate-cpu.json"
    runtime_file.write_text(json.dumps({**runtime, "local_debug": str(tmp_path)}))
    handoff = tmp_path / "candidate-review.zip"
    with pytest.raises(ValueError, match="reviewed dataset lineage"):
        build_handoff(run, runtime_file, handoff, variant=variant)
    with pytest.raises(ValueError, match="do not match"):
        build_handoff(run, runtime_file, handoff, variant="fp32", fixture=True)

    staged = build_handoff(run, runtime_file, handoff, variant=variant, fixture=True)
    assert staged["status"] == "HOLD" and staged["evidence_basis"] == "synthetic_fixture"
    assert verify_handoff(handoff, expected_sha256=staged["archive_sha256"]) == staged
    repeat = tmp_path / "repeated-review.zip"
    assert build_handoff(run, runtime_file, repeat, variant=variant, fixture=True) == staged
    assert handoff.read_bytes() == repeat.read_bytes()
    with pytest.raises(FileExistsError):
        build_handoff(run, runtime_file, handoff, variant=variant, fixture=True)
    with pytest.raises(ValueError, match="expected SHA-256"):
        verify_handoff(handoff, expected_sha256="0" * 64)

    destination = tmp_path / "hub-workspace"
    assert stage_handoff(handoff, destination, expected_sha256=staged["archive_sha256"]) == staged

    wrong_digest = tmp_path / "wrong-digest-workspace"
    with pytest.raises(ValueError, match="expected SHA-256"):
        stage_handoff(handoff, wrong_digest, expected_sha256="0" * 64)
    assert not wrong_digest.exists()

    occupied = tmp_path / "occupied-workspace"
    occupied.mkdir()
    sentinel = occupied / "sentinel.txt"
    sentinel.write_text("owner's original workspace")
    with pytest.raises(FileExistsError):
        stage_handoff(handoff, occupied, expected_sha256=staged["archive_sha256"])
    assert list(occupied.iterdir()) == [sentinel]
    assert sentinel.read_text() == "owner's original workspace"

    def interrupted_copy(source, destination):
        destination.write(source.read(16))
        raise OSError("fixture write failure")

    interrupted = tmp_path / "interrupted-workspace"
    with monkeypatch.context() as copy_patch:
        copy_patch.setattr("hydroshield.vision_handoff.copyfileobj", interrupted_copy)
        with pytest.raises(OSError, match="fixture write failure"):
            stage_handoff(handoff, interrupted, expected_sha256=staged["archive_sha256"])
    assert not interrupted.exists()

    cli_destination = tmp_path / "cli-hub-workspace"
    monkeypatch.setattr("sys.argv", [
        "vision_handoff", "stage", "--archive", str(handoff),
        "--expected-sha256", staged["archive_sha256"], "--output-dir", str(cli_destination),
    ])
    capsys.readouterr()
    handoff_main()
    assert json.loads(capsys.readouterr().out) == staged

    changed = tmp_path / "changed-review.zip"
    with ZipFile(handoff) as archive, ZipFile(changed, "w") as corrupted:
        assert set(archive.namelist()) == {
            "model.onnx", "README.md", "manifest.json", "preprocessing_contract.json",
            "vision_metrics.json", "runtime_benchmark.json",
        }
        assert {path.name for path in destination.iterdir()} == set(archive.namelist())
        assert {path.name for path in cli_destination.iterdir()} == set(archive.namelist())
        for name in archive.namelist():
            data = archive.read(name)
            assert (destination / name).read_bytes() == data
            assert (cli_destination / name).read_bytes() == data
            if not name.endswith(".onnx"):
                assert str(tmp_path).encode() not in data
            corrupted.writestr(name, data + b"changed" if name == "model.onnx" else data)
        manifest_entry = json.loads(archive.read("manifest.json"))
        assert manifest_entry["baseline_deltas"] == report["onnx_baseline_deltas"][variant]
        assert manifest_entry["calibration_probe_sha256"] == verification["benchmark_input_sha256"]
        assert manifest_entry["schema_version"] == 2
        assert manifest_entry["target_checks"]["model_bytes"] == "MET"
        assert set(manifest_entry["target_checks"]) == {
            "water_iou", "water_dice", "water_precision", "water_recall", "warm_p95_ms",
            "peak_process_rss_bytes", "model_bytes",
        }
        assert b"Water pixel F1" in archive.read("README.md")
        assert b"Graph timing excludes" in archive.read("README.md")
    with pytest.raises(ValueError, match="artifact differs from its inventory"):
        verify_handoff(changed)
    tampered_destination = tmp_path / "tampered-workspace"
    with pytest.raises(ValueError, match="artifact differs from its inventory"):
        stage_handoff(changed, tampered_destination, expected_sha256=sha256(changed))
    assert not tampered_destination.exists()

    for evidence in ("changed", "missing", "legacy"):
        modified = tmp_path / f"{evidence}-scorecard.zip"
        with ZipFile(handoff) as source, ZipFile(modified, "w") as recovered:
            for member in source.namelist():
                data = source.read(member)
                if member == "manifest.json":
                    recorded = json.loads(data)
                    if evidence == "changed":
                        recorded["target_checks"]["model_bytes"] = "MISSED"
                    else:
                        recorded.pop("target_checks")
                        if evidence == "legacy":
                            recorded["schema_version"] = 1
                    data = json.dumps(recorded).encode()
                recovered.writestr(member, data)
        if evidence == "legacy":
            assert verify_handoff(modified)["status"] == "HOLD"
        else:
            with pytest.raises(ValueError, match="candidate target checks differ"):
                verify_handoff(modified)

    runtime_file.write_text(json.dumps(runtime | {"input_sha256": "0" * 64}))
    with pytest.raises(ValueError, match="verified calibration probe"):
        build_handoff(run, runtime_file, tmp_path / "bad-input.zip", variant=variant, fixture=True)

    with pytest.raises(FileExistsError):
        verify_export(run, manifest)
    for variant in ("fp16_weights", "int16_weights"):
        artifact = verification_path.parent / f"model_{variant}.onnx"
        contents = artifact.read_bytes()
        artifact.write_bytes(b"replacement")
        with pytest.raises(ValueError, match="compact ONNX differs"):
            open_candidate(run, variant=variant)
        artifact.write_bytes(contents)


def test_candidate_targets_use_strict_bounds_and_keep_unavailable_quality():
    from hydroshield.vision_metrics import VisionLockedTestMetrics, candidate_target_checks

    metrics = VisionLockedTestMetrics(
        evaluation_scope="public_camera_grouped_onnx_test", model_sha256="1" * 64,
        checkpoint_sha256="2" * 64, source_manifest_sha256="3" * 64,
        locked_report_sha256="4" * 64, mask_threshold=0.5, test_samples=3, test_groups=2,
        water_iou=0.82, water_dice=0.8501, water_precision=None, water_recall=0.85,
        mean_boundary_f1=1.0, mean_expected_calibration_error=None, mean_brier_score=None,
    )
    assert candidate_target_checks(
        metrics, warm_p95_ms=100.0, peak_process_rss_bytes=449_999_999, model_bytes=8_000_000,
    ) == {
        "water_iou": "MISSED", "water_dice": "MET", "water_precision": "UNAVAILABLE",
        "water_recall": "MISSED", "warm_p95_ms": "MISSED", "peak_process_rss_bytes": "MET",
        "model_bytes": "MISSED",
    }
