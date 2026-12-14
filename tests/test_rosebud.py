from __future__ import annotations

from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from types import SimpleNamespace
from zipfile import ZipFile

import numpy as np
from PIL import Image
import pytest

from hydroshield.evaluation import rosebud, rosebud_reference
from hydroshield.evaluation.vision_preview import create_fixture
from hydroshield.reviewed_bundle import sha256_file
from hydroshield.vision_metrics import VisionLockedTestMetrics


def _mock_release(tmp_path: Path, monkeypatch, image: bytes, masks: list[np.ndarray]) -> Path:
    archive_path = tmp_path / "ROSEBUD-SD.zip"
    pairs = []
    with ZipFile(archive_path, mode="x") as archive:
        for index, mask in enumerate(masks, start=1):
            frame = f"{index:03d}"
            stream = BytesIO()
            Image.fromarray(mask).save(stream, format="PNG")
            label = stream.getvalue()
            archive.writestr(f"SD/images/{frame}.png", image)
            archive.writestr(f"SD/intclass_binary_water_masks/{frame}.png", label)
            pairs.append(f"{frame},{sha256(image).hexdigest()},{sha256(label).hexdigest()}\n")
    monkeypatch.setattr(rosebud, "ARCHIVE_SHA256", sha256_file(archive_path))
    monkeypatch.setattr(rosebud, "PAIR_LIST_SHA256", sha256("".join(pairs).encode("ascii")).hexdigest())
    monkeypatch.setattr(rosebud, "SIZE", (128, 128))
    monkeypatch.setattr(rosebud, "TRAVERSALS", (("river-a", range(1, 2)), ("river-b", range(2, 3))))
    return archive_path


def test_external_evaluation_binds_reviewed_input_and_keeps_rivers_separate(tmp_path, monkeypatch):
    segmenter, image_path, truth = create_fixture(tmp_path)
    data = _mock_release(
        tmp_path, monkeypatch, image_path.read_bytes(),
        [truth.astype(np.uint8), np.zeros(truth.shape, dtype=np.uint8)],
    )
    checked = rosebud.verify_pairs(data)
    assert checked["traversals"] == {
        "river-a": {"frames": 1, "dry_masks": 0},
        "river-b": {"frames": 1, "dry_masks": 1},
    }
    locked_report = tmp_path / "locked_test_report.json"
    locked_report.write_text("locked test fixture\n")
    locked = VisionLockedTestMetrics(
        evaluation_scope="public_camera_grouped_onnx_test",
        model_sha256=sha256_file(segmenter.model_path),
        checkpoint_sha256="a" * 64,
        source_manifest_sha256="b" * 64,
        locked_report_sha256=sha256_file(locked_report),
        mask_threshold=segmenter.mask_threshold,
        test_samples=1, test_groups=1,
        water_iou=0.5, water_dice=0.5, water_precision=0.5, water_recall=0.5,
        mean_boundary_f1=0.5, mean_expected_calibration_error=None, mean_brier_score=None,
    )
    bundle = SimpleNamespace(output_manifest_sha256="c" * 64, receipt_sha256="d" * 64)
    monkeypatch.setattr(rosebud, "verify_reviewed_bundle", lambda _: bundle)
    monkeypatch.setattr(rosebud, "open_candidate", lambda *_, **__: (segmenter, None))
    with pytest.raises(ValueError, match="completed locked FP32 ONNX test"):
        rosebud.evaluate(data, tmp_path, tmp_path)
    monkeypatch.setattr(rosebud, "open_candidate", lambda *_, **__: (segmenter, locked))
    with pytest.raises(ValueError, match="bind different manifests"):
        rosebud.evaluate(data, tmp_path, tmp_path)
    assert not (tmp_path / rosebud.REPORT_NAME).exists()

    bundle.output_manifest_sha256 = locked.source_manifest_sha256
    result = rosebud.evaluate(data, tmp_path, tmp_path)
    report = json.loads(result.read_bytes())
    assert report["status"] == "COMPLETE"
    assert report["mastr_refreeze_receipt_sha256"] == bundle.receipt_sha256
    assert report["locked_candidate"]["model_sha256"] == locked.model_sha256
    a, b = (report["traversals"][site] for site in ("river-a", "river-b"))
    assert a["model"]["pooled"]["water_iou"] > 0.5
    assert a["model"]["dry_scene_false_positive_rate"] is None
    assert b["model"]["pooled"]["water_iou"] == 0
    assert b["model"]["dry_scene_false_positive_rate"] == 1.0
    assert {name for name in a if name != "model"} == set(rosebud.FIXED_WATER_MASK_RULES)
    assert a["lower_half"]["boundary_tolerance_pixels"] == 3
    with pytest.raises(FileExistsError, match="external test attempt already exists"):
        rosebud.evaluate(data, tmp_path, tmp_path)


def test_external_check_refuses_display_mask_and_archive_drift(tmp_path, monkeypatch):
    image = BytesIO()
    Image.new("RGB", (128, 128)).save(image, format="PNG")
    truth = np.zeros((128, 128), dtype=np.uint8)
    display_mask = truth.copy()
    display_mask[0, 0] = 255
    data = _mock_release(tmp_path, monkeypatch, image.getvalue(), [truth, display_mask])
    with pytest.raises(ValueError, match="class IDs outside 0 and 1"):
        rosebud.verify_pairs(data)
    with data.open("ab") as stream:
        stream.write(b"changed archive bytes")
    with pytest.raises(ValueError, match="archive SHA-256 differs"):
        rosebud.verify_pairs(data)


def test_published_reference_preserves_native_metrics_and_onnx_disagreement(tmp_path, monkeypatch):
    _, image_path, truth = create_fixture(tmp_path)
    truth = truth.astype(np.uint8)
    dry = np.zeros_like(truth)
    data = _mock_release(tmp_path, monkeypatch, image_path.read_bytes(), [truth, dry])
    changed = truth.copy()
    changed[0, 0] ^= 1

    def predict(frame):
        assert frame.shape == (*truth.shape, 3)
        return {"pytorch": truth, "onnx_fp32": truth, "onnx_fp16_weights": changed}

    with rosebud._verified_archive(data) as archive:
        report = rosebud_reference._score(archive, predict)
    a, b = [report["traversals"][group] for group in ("river-a", "river-b")]
    assert a["pytorch"]["pooled"]["water_iou"] == 1.0
    assert a["pytorch"]["macro"]["mean_boundary_f1"] == 1.0
    assert b["pytorch"]["dry_scene_false_positive_rate"] == 1.0
    assert b["lower_half"]["sample_count"] == 1
    assert a["pytorch"] == a["onnx_fp32"]
    assert report["native_mask_parity"]["river-a"]["onnx_fp16_weights"] == {
        "identical_frames": 0, "different_pixels": 1, "total_pixels": truth.size,
        "maximum_frame_disagreement": 1 / truth.size,
    }


def test_published_reference_rejects_replaced_onnx_graph(tmp_path, monkeypatch):
    variants = {}
    for variant in rosebud_reference.ONNX_VARIANTS:
        body = variant.encode()
        (tmp_path / f"ade20k_reference_{variant}.onnx").write_bytes(body)
        variants[variant] = {"sha256": sha256(body).hexdigest(), "bytes": len(body)}
    (tmp_path / "LICENSE").write_bytes(b"license fixture")
    receipt = json.dumps({"variants": variants}).encode()
    (tmp_path / "research-reference.json").write_bytes(receipt)
    monkeypatch.setattr(rosebud_reference, "EXPORT_RECEIPT_SHA256", sha256(receipt).hexdigest())
    monkeypatch.setattr(rosebud_reference, "LICENSE_SHA256", sha256(b"license fixture").hexdigest())
    assert rosebud_reference._verified_graphs(tmp_path)[0] == variants
    (tmp_path / "ade20k_reference_fp16_weights.onnx").write_bytes(b"replaced")
    with pytest.raises(ValueError, match="differ from the frozen artifact: fp16_weights"):
        rosebud_reference._verified_graphs(tmp_path)
