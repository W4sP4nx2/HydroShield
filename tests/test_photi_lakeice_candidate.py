from hashlib import sha256
from io import BytesIO
import json
import tarfile
from types import SimpleNamespace

import numpy as np
from PIL import Image
import pytest

from hydroshield.evaluation import photi_lakeice_baselines as baseline
from hydroshield.evaluation import photi_lakeice_candidate as candidate
from hydroshield.evaluation.vision_preview import create_fixture
from hydroshield.reviewed_bundle import sha256_file
from hydroshield.vision_metrics import VisionLockedTestMetrics


def _png(array):
    stream = BytesIO()
    Image.fromarray(array).save(stream, format="PNG")
    return stream.getvalue()


def _tar_entry(archive, key, category, payload):
    camera, winter, stem = key
    entry = tarfile.TarInfo(f"Dataset/StMoritz/{winter}/{camera}/{category}/{stem}.png")
    entry.size = len(payload)
    archive.addfile(entry, BytesIO(payload))


@pytest.fixture
def external_trial(tmp_path, monkeypatch):
    segmenter, frame, truth = create_fixture(tmp_path)
    frame_data = frame.read_bytes()
    rgba = baseline.PALETTE
    wet = np.where(truth[..., None], rgba["liquid_water"], rgba["snow"]).astype(np.uint8)
    dry = np.full_like(wet, rgba["ice"])
    unknown_encoding = np.zeros(truth.shape, dtype=np.uint8)
    data = {
        ("Cam0", "Winter17-18", "visible"): _png(wet),
        ("Cam1", "Winter16-17", "frozen"): _png(dry),
        ("Cam0", "Winter16-17", "held"): _png(unknown_encoding),
    }
    path = tmp_path / "fixture.tar.xz"
    with tarfile.open(path, "w:xz") as archive:
        # Opposite order confirms that pairing never depends on tar member order.
        for key in reversed(data):
            _tar_entry(archive, key, "Data", frame_data)
        for key, label in data.items():
            _tar_entry(archive, key, "Labels", label)

    image_digest = sha256(frame_data).hexdigest()
    lines = [",".join((*key, image_digest, sha256(data[key]).hexdigest())) for key in sorted(data)]
    pair_digest = sha256(("\n".join(lines) + "\n").encode()).hexdigest()
    for module in (baseline, candidate):
        monkeypatch.setattr(module, "ARCHIVE_SHA256", sha256_file(path))
        monkeypatch.setattr(module, "PAIR_LIST_SHA256", pair_digest)

    manifest = tmp_path / "manifest.csv"
    manifest.write_text(
        "sample_id,modality,dataset,content_sha256\n"
        f"example,image,mastr1325,{'f' * 64}\n"
    )
    locked_report = tmp_path / "locked_test_report.json"
    locked_report.write_text("synthetic verification receipt\n")
    locked = VisionLockedTestMetrics(
        evaluation_scope="public_camera_grouped_onnx_test",
        model_sha256=sha256_file(segmenter.model_path),
        checkpoint_sha256="a" * 64,
        source_manifest_sha256=sha256_file(manifest),
        locked_report_sha256=sha256_file(locked_report),
        mask_threshold=segmenter.mask_threshold,
        test_samples=1, test_groups=1,
        water_iou=0.5, water_dice=0.5, water_precision=0.5, water_recall=0.5,
        mean_boundary_f1=0.5, mean_expected_calibration_error=None, mean_brier_score=None,
    )
    refreeze = SimpleNamespace(
        output_manifest_sha256=locked.source_manifest_sha256,
        output_sample_count=1,
        receipt_sha256="d" * 64,
    )
    monkeypatch.setattr(candidate, "verify_reviewed_bundle", lambda _: refreeze)
    trial = SimpleNamespace(
        archive=path, model=segmenter, locked=locked, refreeze=refreeze, manifest=manifest,
        image_sha256=image_digest, run_dir=tmp_path, locked_report=locked_report,
        receipt=tmp_path / candidate.REPORT_NAME,
    )
    monkeypatch.setattr(candidate, "open_candidate", lambda _, *, variant: (trial.model, trial.locked))
    return trial


def test_locked_trial_uses_one_scoring_cohort_and_keeps_held_masks_unscored(external_trial, monkeypatch):
    trial = external_trial
    fixed = baseline.evaluate(trial.archive)
    infer = trial.model.inspect_frame_bytes
    calls = []

    def inspect(payload):
        calls.append(sha256(payload).hexdigest())
        return infer(payload)

    monkeypatch.setattr(trial.model, "inspect_frame_bytes", inspect)
    receipt = candidate.evaluate(trial.archive, trial.run_dir, trial.run_dir)
    report = json.loads(receipt.read_bytes())
    assert report["status"] == "COMPLETE"
    assert report["locked_candidate"]["model_sha256"] == trial.locked.model_sha256
    assert report["mastr_refreeze_receipt_sha256"] == trial.refreeze.receipt_sha256
    assert report["exact_image_byte_overlap"] == {
        "reviewed_mastr_rows": 1, "fixed_photi_frames": 3, "matching_file_sha256_pairs": 0,
    }
    assert calls == [trial.image_sha256, trial.image_sha256]
    assert report["pooled"]["scored_frames"] == 2
    compared = report["pooled"]["rules"].copy()
    model = compared.pop("model")
    assert compared == fixed["pooled"]["rules"]
    assert model["water_recall"] > 0.5
    assert model["dry_scene_false_positive_rate"] == 1.0
    delta = report["pooled"]["candidate_minus_rule"]
    assert delta["all_background"]["water_iou"] == model["water_iou"]
    assert delta["all_background"]["dry_scene_false_positive_rate"] == 1.0
    held = next(group for group in report["camera_winters"] if group["non_rgb_masks"])
    assert held["scored_frames"] == 0
    assert held["rules"]["model"]["dry_scene_false_positive_rate"] is None
    assert held["candidate_minus_rule"]["all_background"]["water_iou"] is None
    with pytest.raises(FileExistsError, match="external test attempt already exists"):
        candidate.evaluate(trial.archive, trial.run_dir, trial.run_dir)


def test_trial_rejects_unlocked_mismatched_and_overlapping_evidence(external_trial):
    trial = external_trial
    locked = trial.locked
    trial.locked = None
    with pytest.raises(ValueError, match="completed locked FP32 ONNX"):
        candidate.evaluate(trial.archive, trial.run_dir, trial.run_dir)
    trial.locked = locked.model_copy(update={"source_manifest_sha256": "a" * 64})
    with pytest.raises(ValueError, match="bind different manifests"):
        candidate.evaluate(trial.archive, trial.run_dir, trial.run_dir)
    trial.manifest.write_text(trial.manifest.read_text().replace("f" * 64, trial.image_sha256))
    digest = sha256_file(trial.manifest)
    trial.refreeze.output_manifest_sha256 = digest
    trial.locked = locked.model_copy(update={"source_manifest_sha256": digest})
    with pytest.raises(ValueError, match="byte-identical"):
        candidate.evaluate(trial.archive, trial.run_dir, trial.run_dir)
    assert not trial.model.loaded
    assert not trial.receipt.exists()


def test_artifact_drift_preserves_incomplete_attempt(external_trial, monkeypatch):
    trial = external_trial
    inspect = trial.model.inspect_frame_bytes

    def tamper(payload):
        trial.locked_report.write_text("modified during the external trial")
        return inspect(payload)

    monkeypatch.setattr(trial.model, "inspect_frame_bytes", tamper)
    with pytest.raises(ValueError, match="changed during evaluation: locked_test_report.json"):
        candidate.evaluate(trial.archive, trial.run_dir, trial.run_dir)
    report = json.loads(trial.receipt.read_bytes())
    assert report["status"] == "STARTED"
    assert "pooled" not in report
