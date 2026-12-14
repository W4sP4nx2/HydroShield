from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import onnx
from onnx import TensorProto, helper, numpy_helper
from PIL import Image
import pytest

from backend.app.vision.preprocess import bgr_to_rgb, decode_bgr_image
from hydroshield.evaluation.camera_fingerprints import serving_rgb_sha256
from hydroshield.evaluation.evaluate_target_camera import _native_rgb_digest, score_target_holdout


def _hash(path):
    return sha256(path.read_bytes()).hexdigest()


def _seal(path, payload):
    path.write_text(json.dumps(payload), encoding="utf-8")
    return _hash(path)


def _bottom_half_model(path):
    logits = np.zeros((1, 2, 128, 128), dtype=np.float32)
    logits[0, 1, :64, :] = -10.0
    logits[0, 1, 64:, :] = 10.0
    graph = helper.make_graph(
        [helper.make_node("Constant", [], ["logits"], value=numpy_helper.from_array(logits))],
        "generated-target-fixture",
        [helper.make_tensor_value_info("pixel_values", TensorProto.FLOAT, [1, 3, 512, 512])],
        [helper.make_tensor_value_info("logits", TensorProto.FLOAT, [1, 2, 128, 128])],
    )
    model = helper.make_model(graph, opset_imports=[helper.make_operatorsetid("", 13)], ir_version=8)
    onnx.save(model, path)


@pytest.fixture
def fixture(tmp_path):
    paths = {
        role: tmp_path / f"{role}.json"
        for role in ("holdout", "capture_index", "development_inventory", "calibration", "approval")
    }
    data_root = tmp_path / "site-data"
    data_root.mkdir()
    model = tmp_path / "approved.onnx"
    _bottom_half_model(model)
    scope = {"jurisdiction": "Qld", "basin_id": "basin-A", "station_id": "station-A"}
    capture_rows = {}
    holdout_rows = []
    for frame_id, (event, waterline) in enumerate((
        ("event-1", 20), ("event-1", 20), ("event-2", 7), ("event-3", 40),
    )):
        image = np.random.default_rng(frame_id).integers(0, 256, (40, 40, 3), dtype=np.uint8)
        frame_name = f"frame-{frame_id}.png"
        image_path = data_root / frame_name
        Image.fromarray(image).save(image_path)
        truth = np.zeros((40, 40), dtype=np.uint8)
        truth[waterline:] = 1
        mask_name = f"mask-{frame_id}.png"
        mask_path = data_root / mask_name
        Image.fromarray(truth).save(mask_path)
        capture_rows[frame_name] = {
            **scope, "record_id": f"capture-{frame_id}", "camera_id": "cam-A",
            "source_revision": "fixture-revision", "observed_at_utc": "2026-12-10T00:00:00Z",
            "frame_bytes": image_path.stat().st_size, "frame_sha256": _hash(image_path),
        }
        holdout_rows.append({
            "capture_record_id": f"capture-{frame_id}", "mask_path": mask_name,
            "mask_sha256": _hash(mask_path), "label_adjudication_id": "adjudication-1",
            "event_id": event, "capture_sequence_id": f"sequence-{frame_id}",
            "duplicate_group_id": f"test-group-{frame_id}",
        })

    calibration_sha = _seal(paths["calibration"], {
        "schema_version": 1, "status": "frozen", "mask_threshold": 0.5, "conformal_qhat": 0.5,
    })
    captures = {"schema_version": 1, "frames": capture_rows}
    development = {
        "schema_version": 2, "evidence_class": "vision_development_inventory",
        "model_sha256": _hash(model), "calibration_sha256": calibration_sha,
        "frames": [{
            "role": "calibration", "frame_sha256": "f" * 64, "native_rgb_sha256": "e" * 64,
            "serving_rgb_sha256": "c" * 64,
            "capture_sequence_id": "dev-sequence", "event_id": "dev-event", "duplicate_group_id": "dev-group",
        }],
    }
    holdout = {
        "schema_version": 1, "evidence_class": "approved_target_camera_holdout", "frames": holdout_rows,
    }
    approval = {
        **scope, "schema_version": 2, "evidence_class": "target_vision_acceptance_contract",
        "release_id": "target-fixture", "model_sha256": _hash(model), "calibration_sha256": calibration_sha,
        "camera_ids": ["cam-A"], "edge_profile": "single-site", "measured_device": "Fixture CPU",
        "cpu_threads": 1, "max_concurrent_inferences": 1,
        "authority_reference": "generated-approval-only",
        "benchmark_capture_index_sha256": "d" * 64,
        "onnx_parity_sha256": "e" * 64,
        "limits": {
            "min_dry_frames": 1, "max_dry_frame_false_positive_rate": 1.0,
            "boundary_tolerance_px": 3, "min_boundary_f1": 0.4, "max_mask_disagreement": 0.01,
            "max_p95_ms": 50.0, "max_peak_rss_bytes": 300000000,
        },
    }

    def reseal():
        holdout["capture_index_sha256"] = _seal(paths["capture_index"], captures)
        holdout["development_inventory_sha256"] = _seal(paths["development_inventory"], development)
        approval["holdout_sha256"] = _seal(paths["holdout"], holdout)
        arguments["approved_acceptance_sha256"] = _seal(paths["approval"], approval)

    output = tmp_path / "fresh-evaluation"
    arguments = {
        **{f"{key}_path": value for key, value in paths.items()},
        "data_root": data_root, "model_path": model, "output": output,
    }
    reseal()
    return SimpleNamespace(
        paths=paths, input_root=data_root, output=output, captures=captures, holdout=holdout,
        development=development, approval=approval, reseal=reseal, arguments=arguments,
    )


def _attempt(fixture):
    return json.loads((fixture.output / "attempt.json").read_text())


def test_target_evaluation_reuses_onnx_and_scores_event_weighted_boundaries(fixture):
    result = score_target_holdout(**fixture.arguments)
    assert result.evaluated_frames == 4
    assert result.evaluated_groups == 3
    assert result.schema_version == result.development_inventory_schema_version == 2
    assert result.development_inventory_sha256 == _hash(fixture.paths["development_inventory"])
    assert result.boundary_f1 == pytest.approx(0.5)
    assert (result.evaluated_dry_frames, result.dry_false_positive_frames) == (1, 1)
    attempt = _attempt(fixture)
    assert attempt["status"] == "MEASURED"
    assert attempt["events_with_reference_boundaries"] == 2
    assert attempt["frames_with_reference_boundaries"] == 3
    receipt = fixture.output / "target_evaluation.json"
    assert attempt["target_evaluation_sha256"] == _hash(receipt)
    with pytest.raises(FileExistsError):
        score_target_holdout(**fixture.arguments)


@pytest.mark.parametrize("field", ["event_id", "capture_sequence_id", "duplicate_group_id", "frame_sha256"])
def test_cannot_score_when_the_approved_holdout_overlaps_development(fixture, field):
    if field == "frame_sha256":
        overlapping = fixture.captures["frames"]["frame-0.png"][field]
    else:
        overlapping = fixture.holdout["frames"][0][field]
    fixture.development["frames"][0][field] = overlapping
    fixture.reseal()
    with pytest.raises(ValueError, match="dependency group with development"):
        score_target_holdout(**fixture.arguments)
    assert not fixture.output.exists()


@pytest.mark.parametrize("field", ["capture_sequence_id", "duplicate_group_id"])
def test_holdout_dependency_cannot_vote_in_multiple_events(fixture, field):
    fixture.approval["limits"]["min_boundary_f1"] = 0.60
    first, second = fixture.holdout["frames"][:2]
    independent_dependency = second[field]
    second[field] = first[field]
    fixture.reseal()

    grouped = score_target_holdout(**fixture.arguments)
    assert grouped.boundary_f1 == pytest.approx(0.50)
    assert _attempt(fixture)["status"] == "HOLD"

    second["event_id"] = "event-alias"
    fixture.reseal()
    alias_output = fixture.output.with_name("event-alias")
    alias_arguments = {**fixture.arguments, "output": alias_output}
    with pytest.raises(ValueError, match=f"shares {field} across different events"):
        score_target_holdout(**alias_arguments)
    assert not alias_output.exists()

    second[field] = independent_dependency
    fixture.reseal()
    independent_output = fixture.output.with_name("independent-events")
    independent = score_target_holdout(**{**fixture.arguments, "output": independent_output})
    assert independent.evaluated_groups == 4
    assert independent.boundary_f1 == pytest.approx(2 / 3)
    attempt = json.loads((independent_output / "attempt.json").read_text())
    assert attempt["status"] == "MEASURED"


def test_native_rgb_match_blocks_a_different_encoded_file(fixture):
    image_path = fixture.input_root / "frame-0.png"
    original = image_path.read_bytes()
    buffer = BytesIO()
    with Image.open(BytesIO(original)) as image:
        image.save(buffer, format="PNG", compress_level=0)
    assert _native_rgb_digest(original) == _native_rgb_digest(buffer.getvalue())
    assert sha256(original).digest() != sha256(buffer.getvalue()).digest()
    fixture.development["frames"][0].update(
        frame_sha256=sha256(buffer.getvalue()).hexdigest(), native_rgb_sha256=_native_rgb_digest(original),
    )
    fixture.reseal()
    with pytest.raises(ValueError, match="native RGB content"):
        score_target_holdout(**fixture.arguments)
    assert _attempt(fixture)["status"] == "FAILED"
    assert not (fixture.output / "target_evaluation.json").exists()


def test_scope_must_match_the_reviewed_station_even_after_resealing(fixture):
    fixture.captures["frames"]["frame-0.png"]["station_id"] = "other-station"
    fixture.reseal()
    with pytest.raises(ValueError, match="outside the approved station"):
        score_target_holdout(**fixture.arguments)


def test_masks_are_frozen_and_post_reservation_failure_is_retained(fixture):
    mask_path = fixture.input_root / "mask-0.png"
    mask_path.write_bytes(mask_path.read_bytes() + b"changed")
    with pytest.raises(ValueError, match="holdout mask SHA-256"):
        score_target_holdout(**fixture.arguments)
    attempt = _attempt(fixture)
    assert attempt["status"] == "FAILED"
    assert attempt["failed_capture_record_id"] == "capture-0"
    assert attempt["evaluated_frames"] == 0
    assert not (fixture.output / "target_evaluation.json").exists()
    with pytest.raises(FileExistsError):
        score_target_holdout(**fixture.arguments)


def test_rules_are_frozen_and_below_limit_measurements_are_held(fixture):
    fixture.approval["limits"]["min_boundary_f1"] = 0.6
    fixture.reseal()
    result = score_target_holdout(**fixture.arguments)
    assert result.boundary_f1 < 0.6
    assert _attempt(fixture)["status"] == "HOLD"


def test_approval_bytes_must_match_out_of_band_review(fixture):
    path: Path = fixture.paths["approval"]
    path.write_bytes(path.read_bytes() + b"\n")
    with pytest.raises(ValueError, match="acceptance contract SHA-256"):
        score_target_holdout(**fixture.arguments)
    assert not fixture.output.exists()


def test_changed_capture_bytes_do_not_reach_onnx(fixture):
    path = fixture.input_root / "frame-0.png"
    path.write_bytes(path.read_bytes() + b"change")
    with pytest.raises(ValueError, match="frame bytes differ"):
        score_target_holdout(**fixture.arguments)
    assert _attempt(fixture)["status"] == "FAILED"
    assert not (fixture.output / "target_evaluation.json").exists()


def test_unscored_mask_cannot_count_as_a_dry_frame(fixture):
    path = fixture.input_root / "mask-0.png"
    Image.fromarray(np.full((40, 40), 255, dtype=np.uint8)).save(path)
    fixture.holdout["frames"][0]["mask_sha256"] = _hash(path)
    fixture.reseal()
    with pytest.raises(ValueError, match="no scored pixels"):
        score_target_holdout(**fixture.arguments)
    assert _attempt(fixture)["status"] == "FAILED"
    assert not (fixture.output / "target_evaluation.json").exists()


def test_serving_digest_blocks_orientation_normalized_reencode(fixture):
    image_path = fixture.input_root / "frame-0.png"
    jpeg = BytesIO()
    orientation = Image.Exif()
    orientation[274] = 6
    with Image.open(image_path) as image:
        image.save(jpeg, format="JPEG", exif=orientation)
    development_bytes = jpeg.getvalue()

    serving_rgb = bgr_to_rgb(decode_bgr_image(development_bytes))
    Image.fromarray(serving_rgb).save(image_path)
    holdout_bytes = image_path.read_bytes()
    assert _native_rgb_digest(development_bytes) != _native_rgb_digest(holdout_bytes)
    assert serving_rgb_sha256(development_bytes) == serving_rgb_sha256(holdout_bytes)
    fixture.captures["frames"]["frame-0.png"].update(
        frame_bytes=len(holdout_bytes), frame_sha256=sha256(holdout_bytes).hexdigest(),
    )
    fixture.development["frames"][0].update(
        frame_sha256=sha256(development_bytes).hexdigest(),
        native_rgb_sha256=_native_rgb_digest(development_bytes),
        serving_rgb_sha256=serving_rgb_sha256(development_bytes),
    )
    fixture.reseal()
    with pytest.raises(ValueError, match="repeats serving RGB"):
        score_target_holdout(**fixture.arguments)
    assert _attempt(fixture)["status"] == "FAILED"
    assert not (fixture.output / "target_evaluation.json").exists()


def test_unversioned_serving_fingerprints_cannot_qualify_target_holdout(fixture):
    fixture.development["schema_version"] = 1
    fixture.development["frames"][0].pop("serving_rgb_sha256")
    fixture.reseal()
    with pytest.raises(ValueError, match="schema_version"):
        score_target_holdout(**fixture.arguments)
    assert not fixture.output.exists()
