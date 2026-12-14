from datetime import UTC, datetime, timedelta
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys

import numpy as np
import onnx
from onnx import TensorProto, helper, numpy_helper
from PIL import Image
import pytest


FRAME_SIZE = 64
METRES_PER_PIXEL = 0.045
GAUGE_INTERCEPT_M = 7.2
CALIBRATION_ROWS = (12, 30, 51)
VALIDATION_ROWS = (20, 40)


def _digest(path: Path) -> str:
    return sha256(path.read_bytes()).hexdigest()


def _write_json(path: Path, payload: dict) -> str:
    path.write_text(json.dumps(payload), encoding="utf-8")
    return _digest(path)


def _write_model(path: Path) -> None:
    graph = helper.make_graph(
        [
            helper.make_node("Gather", ["pixel_values", "red_index"], ["water_logit"], axis=1),
            helper.make_node("Sub", ["water_logit", "water_logit"], ["background_logit"]),
            helper.make_node("Concat", ["background_logit", "water_logit"], ["logits"], axis=1),
        ],
        "synthetic-vertical-shoreline",
        [helper.make_tensor_value_info("pixel_values", TensorProto.FLOAT, [1, 3, 512, 512])],
        [helper.make_tensor_value_info("logits", TensorProto.FLOAT, [1, 2, 512, 512])],
        [numpy_helper.from_array(np.array([0], dtype=np.int64), name="red_index")],
    )
    model = helper.make_model(graph, opset_imports=[helper.make_operatorsetid("", 13)], ir_version=8)
    onnx.checker.check_model(model)
    onnx.save(model, path)


def _write_image(path: Path, row: int, seed: int) -> None:
    # The red channel moves from below to above the model's pixel threshold.
    rng = np.random.default_rng(seed)
    rgb = rng.integers(65, 120, (FRAME_SIZE, FRAME_SIZE, 3), dtype=np.uint8)
    rgb[:row, :, 0] = rng.integers(35, 60, rgb[:row, :, 0].shape, dtype=np.uint8)
    rgb[row:, :, 0] = rng.integers(185, 210, rgb[row:, :, 0].shape, dtype=np.uint8)
    Image.fromarray(rgb).save(path)


def make_camera_stage_fixture(root: Path, *, reuse_event: bool = False) -> dict[str, Path]:
    """Create fixed synthetic camera images and gauge levels from predefined rows."""
    root.mkdir(parents=True)
    paths = {key: root / f"{key}.json" for key in (
        "plan", "vision_calibration", "calibration_pairs", "calibration_captures",
        "validation_pairs", "validation_captures",
    )}
    paths["model"] = root / "synthetic-shoreline.onnx"
    paths["data_root"] = root / "frames"
    paths["data_root"].mkdir()
    _write_model(paths["model"])
    calibration_sha256 = _write_json(paths["vision_calibration"], {
        "schema_version": 1, "status": "frozen", "mask_threshold": 0.5, "conformal_qhat": 0.15,
    })

    capture_scope = {
        "jurisdiction": "fixture-region",
        "basin_id": "fixture-basin",
        "station_id": "fixture-station",
        "camera_id": "fixture-camera",
        "source_revision": "fixture-geometry-revision",
    }
    gauge = {
        "gauge_id": "fixture-gauge",
        "gauge_datum": "fixture-datum",
        "gauge_source_revision": "fixture-gauge-revision",
    }
    pair_digests = {}
    for role, day, rows in (
        ("calibration", 1, CALIBRATION_ROWS), ("validation", 2, VALIDATION_ROWS),
    ):
        captures = {}
        pairs = []
        for index, row in enumerate(rows):
            capture_id = f"{role}-{index}"
            event_id = f"event-{capture_id}"
            if reuse_event and capture_id == "validation-0":
                event_id = "event-calibration-0"
            capture_time = datetime(2026, 1, day, 0, index, tzinfo=UTC)
            image = paths["data_root"] / f"{capture_id}.png"
            _write_image(image, row, seed=day * 10 + index)
            captures[image.name] = {
                **capture_scope,
                "record_id": capture_id,
                "observed_at_utc": capture_time.isoformat(),
                "frame_sha256": _digest(image),
                "frame_bytes": image.stat().st_size,
            }
            pairs.append({
                "capture_record_id": capture_id,
                "event_id": event_id,
                "capture_sequence_id": f"sequence-{capture_id}",
                "duplicate_group_id": f"duplicate-{capture_id}",
                "gauge_reading_id": f"gauge-{capture_id}",
                "gauge_observed_at_utc": (capture_time + timedelta(seconds=1)).isoformat(),
                "gauge_level_m": GAUGE_INTERCEPT_M - METRES_PER_PIXEL * row,
                "gauge_quality": "accepted",
            })
        capture_sha = _write_json(paths[f"{role}_captures"], {"schema_version": 1, "frames": captures})
        pair_digests[f"{role}_pairs_sha256"] = _write_json(paths[f"{role}_pairs"], {
            **gauge, "schema_version": 1, "role": role, "capture_index_sha256": capture_sha, "pairs": pairs,
        })

    _write_json(paths["plan"], {
        **capture_scope,
        **gauge,
        **pair_digests,
        "schema_version": 1,
        "evidence_class": "synthetic_fixture",
        "authority_reference": "synthetic-fixture-only",
        "camera_pose_reference": "fixed-synthetic-camera",
        "frame_width_px": FRAME_SIZE,
        "frame_height_px": FRAME_SIZE,
        "model_sha256": _digest(paths["model"]),
        "vision_calibration_sha256": calibration_sha256,
        "max_clock_skew_seconds": 2.0,
        "limits": {
            "min_calibration_events": 3,
            "min_validation_events": 2,
            "max_mae_m": 0.06,
            "max_abs_error_m": 0.08,
        },
        "cpu_threads": 1,
    })
    return paths


def _run_cli(paths: dict[str, Path], output: Path) -> subprocess.CompletedProcess[str]:
    command = [sys.executable, "-m", "hydroshield.evaluation.camera_stage_calibration"]
    for name, path in paths.items():
        command.extend(["--" + name.replace("_", "-"), str(path)])
    command.extend(["--approved-plan-sha256", _digest(paths["plan"]), "--output", str(output)])
    return subprocess.run(command, capture_output=True, text=True, timeout=60, check=False)


def test_stage_study_uses_real_onnx_and_independent_gauge_pairs(tmp_path):
    paths = make_camera_stage_fixture(tmp_path / "inputs")
    output = tmp_path / "study-output"
    result = _run_cli(paths, output)
    assert result.returncode == 0, result.stderr
    receipt_path = output / "camera_stage_calibration.json"
    receipt = json.loads(receipt_path.read_text())
    assert receipt["status"] == "VALIDATED"
    assert receipt["fit"]["meters_per_pixel"] == pytest.approx(METRES_PER_PIXEL, abs=0.003)
    assert receipt["fit"]["intercept_m"] == pytest.approx(GAUGE_INTERCEPT_M, abs=0.075)
    for role, expected_rows in (("calibration", CALIBRATION_ROWS), ("validation", VALIDATION_ROWS)):
        measured_rows = [row["shoreline_row_px"] for row in receipt[f"{role}_observations"]]
        assert measured_rows == pytest.approx(expected_rows, abs=1.0)
    measured = receipt["validation"]
    assert measured["total_pairs"] == measured["tested_pairs"] == measured["validation_events"] == 2
    assert measured["out_of_range_pairs"] == 0
    assert measured["event_macro_mae_m"] <= 0.06
    assert measured["max_abs_error_m"] <= 0.08
    assert measured["min_validated_row_px"] < measured["max_validated_row_px"]
    attempt = json.loads((output / "attempt.json").read_text())
    assert attempt["status"] == "VALIDATED"
    assert attempt["camera_stage_calibration_sha256"] == _digest(receipt_path)


def test_stage_study_rejects_shared_event_before_validation_frames_open(tmp_path):
    paths = make_camera_stage_fixture(tmp_path / "inputs", reuse_event=True)
    for frame in paths["data_root"].glob("validation-*.png"):
        frame.unlink()
    output = tmp_path / "study-output"
    result = _run_cli(paths, output)
    assert result.returncode != 0
    assert "event_id overlap with calibration: validation-0" in result.stderr, result.stderr
    attempt = json.loads((output / "attempt.json").read_text())
    assert (attempt["status"], attempt["phase"], attempt["error_type"]) == ("FAILED", "validation", "ValueError")
    assert not (output / "camera_stage_calibration.json").exists()
