from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys

import numpy as np
import onnx
from onnx import TensorProto, helper, numpy_helper
from PIL import Image

from hydroshield.evaluation.camera_fingerprints import native_rgb_sha256, serving_rgb_sha256


def _digest(path: Path) -> str:
    return sha256(path.read_bytes()).hexdigest()


def _write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload), encoding="utf-8")


def _write_model(path: Path) -> None:
    # The mean of the normalized input separates bright and dark fixtures.
    graph = helper.make_graph(
        [
            helper.make_node("ReduceMean", ["pixel_values"], ["brightness"], axes=[1, 2, 3], keepdims=1),
            helper.make_node("Mul", ["brightness", "scale"], ["water_logit"]),
            helper.make_node("Concat", ["background_logit", "water_logit"], ["logits"], axis=1),
        ],
        "synthetic-camera-confidence",
        [helper.make_tensor_value_info("pixel_values", TensorProto.FLOAT, [1, 3, 512, 512])],
        [helper.make_tensor_value_info("logits", TensorProto.FLOAT, [1, 2, 1, 1])],
        [
            numpy_helper.from_array(np.array(4.0, dtype=np.float32), name="scale"),
            numpy_helper.from_array(np.zeros((1, 1, 1, 1), dtype=np.float32), name="background_logit"),
        ],
    )
    model = helper.make_model(graph, opset_imports=[helper.make_operatorsetid("", 13)], ir_version=8)
    onnx.checker.check_model(model)
    onnx.save(model, path)


def _synthetic_image(seed: int, brightness: int) -> Image.Image:
    noise = np.random.default_rng(seed).integers(-20, 21, size=(40, 40, 3))
    return Image.fromarray((brightness + noise).astype(np.uint8))


def make_camera_confidence_fixture(
    root: Path, *, overlapping_evaluation_event: bool = False, alpha: float = 0.2,
) -> dict[str, Path]:
    """Create a local, synthetic two-role confidence study with real PNG and ONNX bytes."""
    root.mkdir(parents=True, exist_ok=True)
    paths = {role: root / f"{role}.json" for role in (
        "plan", "calibration", "evaluation", "capture_index", "development_inventory", "vision_calibration",
    )}
    paths["data_root"] = root / "frames"
    paths["data_root"].mkdir()
    paths["claim_directory"] = (root / "claims").resolve()
    paths["claim_directory"].mkdir()
    paths["model"] = root / "synthetic-model.onnx"
    _write_model(paths["model"])
    model_sha256 = _digest(paths["model"])
    _write_json(paths["vision_calibration"], {
        "schema_version": 1,
        "status": "frozen",
        "mask_threshold": 0.5,
        "conformal_qhat": 0.15,
    })
    calibration_sha256 = _digest(paths["vision_calibration"])
    development_image = _synthetic_image(0, 125)
    development_path = root / "development.png"
    development_image.save(development_path)
    _write_json(paths["development_inventory"], {
        "schema_version": 2,
        "evidence_class": "vision_development_inventory",
        "model_sha256": model_sha256,
        "calibration_sha256": calibration_sha256,
        "frames": [{
            "role": "train",
            "frame_sha256": _digest(development_path),
            "native_rgb_sha256": native_rgb_sha256(development_image),
            "serving_rgb_sha256": serving_rgb_sha256(development_path.read_bytes()),
            "event_id": "development-event",
            "capture_sequence_id": "development-sequence",
            "duplicate_group_id": "development-duplicate",
        }],
    })

    scope = {"jurisdiction": "fixture-region", "basin_id": "fixture-basin", "station_id": "fixture-station"}
    camera = "fixture-camera"
    capture_rows = {}
    roster_rows = {}
    for role, day, brightness_values in (
        ("calibration", 1, (175, 50, 190, 40)),
        ("evaluation", 2, (225, 24, 215, 28)),
    ):
        roster_rows[role] = []
        for index, (label, brightness) in enumerate(zip(
            ("water", "non_water", "water", "non_water"), brightness_values, strict=True,
        )):
            record_id = f"{role}-{index}"
            event_id = f"event-{record_id}"
            if overlapping_evaluation_event and record_id == "evaluation-0":
                event_id = "event-calibration-0"
            image_path = paths["data_root"] / f"{record_id}.png"
            _synthetic_image(day * 10 + index, brightness).save(image_path)
            capture_rows[image_path.name] = {
                **scope,
                "record_id": record_id,
                "camera_id": camera,
                "source_revision": "synthetic-rehearsal",
                "observed_at_utc": f"2026-11-{day:02d}T00:0{index}:00Z",
                "frame_bytes": image_path.stat().st_size,
                "frame_sha256": _digest(image_path),
            }
            roster_rows[role].append({
                "capture_record_id": record_id,
                "label": label,
                "label_adjudication_id": f"label-{record_id}",
                "event_id": event_id,
                "capture_sequence_id": f"sequence-{record_id}",
                "duplicate_group_id": f"duplicate-{record_id}",
            })

    _write_json(paths["capture_index"], {"schema_version": 1, "frames": capture_rows})
    capture_index_sha256 = _digest(paths["capture_index"])
    for role, frames in roster_rows.items():
        _write_json(paths[role], {
            "schema_version": 1,
            "role": role,
            "capture_index_sha256": capture_index_sha256,
            "frames": frames,
        })
    _write_json(paths["plan"], {
        **scope,
        "schema_version": 1,
        "evidence_class": "synthetic_fixture",
        "authority_reference": "synthetic-fixture-only",
        "model_sha256": model_sha256,
        "vision_calibration_sha256": calibration_sha256,
        "development_inventory_sha256": _digest(paths["development_inventory"]),
        "calibration_roster_sha256": _digest(paths["calibration"]),
        "evaluation_roster_sha256": _digest(paths["evaluation"]),
        "evaluation_claim_directory": str(paths["claim_directory"]),
        "alpha": alpha,
        "camera_ids": [camera],
        "cpu_threads": 1,
    })
    return paths


def _run_cli(
    paths: dict[str, Path], role: str, output: Path, *, fit: Path | None = None,
) -> subprocess.CompletedProcess[str]:
    phase = "fit" if role == "calibration" else "evaluate"
    options = {
        "plan": paths["plan"],
        "approved-plan-sha256": _digest(paths["plan"]),
        "roster": paths[role],
        "capture-index": paths["capture_index"],
        "development-inventory": paths["development_inventory"],
        "data-root": paths["data_root"],
        "model": paths["model"],
        "vision-calibration": paths["vision_calibration"],
        "output": output,
    }
    if fit is not None:
        options.update({"fit": fit, "approved-fit-sha256": _digest(fit)})
    command = [sys.executable, "-m", "hydroshield.evaluation.camera_confidence", phase]
    for option, value in options.items():
        command.extend([f"--{option}", str(value)])
    return subprocess.run(command, capture_output=True, text=True, timeout=45, check=False)


def test_fits_and_evaluates_independent_positive_and_negative_camera_frames(tmp_path):
    inputs = make_camera_confidence_fixture(tmp_path / "inputs")
    unopened_roster = inputs["evaluation"].read_bytes()
    inputs["evaluation"].unlink()
    fit_output = tmp_path / "fit-output"
    result = _run_cli(inputs, "calibration", fit_output)
    assert result.returncode == 0, result.stderr
    inputs["evaluation"].write_bytes(unopened_roster)
    fit_path = fit_output / "confidence_fit.json"
    fit = json.loads(fit_path.read_text())
    assert fit["status"] == "FITTED"
    assert fit["threshold"]["events"] == fit["threshold"]["rank"] == 4
    assert fit["threshold"]["events_by_label"] == {"water": 2, "non_water": 2}
    assert 0.013 < fit["threshold"]["qhat"] < 0.017
    assert len(fit["frames"]) == 4

    output = tmp_path / "evaluation-output"
    result = _run_cli(inputs, "evaluation", output, fit=fit_path)
    assert result.returncode == 0, result.stderr
    evaluation_path = output / "confidence_evaluation.json"
    report = json.loads(evaluation_path.read_text())
    assert report["status"] == "MEASURED"
    metrics = report["metrics"]
    assert metrics["frames"]["count"] == metrics["frames"]["covered"] == metrics["frames"]["singleton"] == 4
    assert metrics["frames"]["wrong_singleton"] == 0
    assert metrics["events"]["count"] == metrics["events"]["all_frames_covered"] == 4
    assert metrics["by_label"].keys() == {"water", "non_water"}
    assert metrics["by_camera"].keys() == {"fixture-camera"}
    attempt = json.loads((output / "attempt.json").read_text())
    assert attempt["status"] == "MEASURED"
    assert attempt["confidence_evaluation_sha256"] == _digest(evaluation_path)

    claim_path = inputs["claim_directory"] / f"{_digest(inputs['evaluation'])}.json"
    assert claim_path.is_file()

    # Copying the approved fit cannot bypass the claim or read a second roster.
    copied_fit = tmp_path / "copied-fit" / fit_path.name
    copied_fit.parent.mkdir()
    copied_fit.write_bytes(fit_path.read_bytes())
    alternative = tmp_path / "alternate-output"
    result = _run_cli(
        inputs | {"evaluation": tmp_path / "missing-roster.json"},
        "evaluation", alternative, fit=copied_fit,
    )
    assert result.returncode != 0
    assert str(claim_path) in result.stderr, result.stderr
    assert "missing-roster.json" not in result.stderr, result.stderr
    attempt = json.loads((alternative / "attempt.json").read_text())
    assert attempt["status"] == "FAILED"
    assert not (alternative / "confidence_evaluation.json").exists()


def test_rejects_cross_role_event_overlap_before_opening_evaluation_images(tmp_path):
    inputs = make_camera_confidence_fixture(tmp_path / "inputs", overlapping_evaluation_event=True)
    fit_output = tmp_path / "fit-output"
    result = _run_cli(inputs, "calibration", fit_output)
    assert result.returncode == 0, result.stderr
    for frame in inputs["data_root"].glob("evaluation-*.png"):
        frame.unlink()
    output = tmp_path / "evaluation-output"
    result = _run_cli(inputs, "evaluation", output, fit=fit_output / "confidence_fit.json")
    assert result.returncode != 0
    assert "event_id overlap with development or calibration" in result.stderr, result.stderr
    attempt = json.loads((output / "attempt.json").read_text())
    assert attempt["status"] == "FAILED"
    assert not (output / "confidence_evaluation.json").exists()


def test_insufficient_calibration_does_not_claim_or_open_evaluation(tmp_path):
    inputs = make_camera_confidence_fixture(tmp_path / "inputs", alpha=0.05)
    inputs["evaluation"].unlink()
    fit_output = tmp_path / "fit-output"
    fitted = _run_cli(inputs, "calibration", fit_output)
    assert fitted.returncode == 0, fitted.stderr
    fit_path = fit_output / "confidence_fit.json"
    fit = json.loads(fit_path.read_bytes())
    assert fit["status"] == "HOLD_INSUFFICIENT_EVENTS"
    assert fit["threshold"]["rank"] == 5

    output = tmp_path / "evaluation-output"
    measured = _run_cli(inputs, "evaluation", output, fit=fit_path)
    assert measured.returncode != 0
    assert "remains sealed: HOLD_INSUFFICIENT_EVENTS" in measured.stderr
    assert not output.exists()
    assert not list(inputs["claim_directory"].iterdir())
