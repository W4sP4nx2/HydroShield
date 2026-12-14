import json
import subprocess
import sys
from hashlib import sha256
from pathlib import Path

import pytest
from PIL import Image

from hydroshield.camera_runtime import collect_runtime_identity
from hydroshield.evaluation.vision_preview import create_fixture
from hydroshield.vision_target_sources import TargetRuntimeEvidence


MODULE = "hydroshield.evaluation.benchmark_target_camera"


def _cli(*arguments):
    return subprocess.run(
        [sys.executable, "-m", MODULE, *(str(item) for item in arguments)],
        capture_output=True,
        text=True,
        timeout=40,
    )


def test_device_probe_and_runtime_identity_keep_model_imports_lazy():
    process = subprocess.run(
        [sys.executable, "-c", """
import sys
from importlib import metadata
import platform

from hydroshield.camera_runtime import collect_runtime_identity
from hydroshield.evaluation.benchmark_target_camera import main

heavy = {"cv2", "numpy", "onnxruntime", "torch"}
assert not heavy.intersection(sys.modules)
assert main(["device"]) == 0
assert not heavy.intersection(sys.modules)

identity = collect_runtime_identity()
assert identity.python_version == platform.python_version()
assert identity.opencv_version == sys.modules["cv2"].__version__
assert identity.onnxruntime_version == metadata.version("onnxruntime")
assert identity.numpy_version == metadata.version("numpy")
assert not {"onnxruntime", "torch"}.intersection(sys.modules)
"""],
        capture_output=True,
        text=True,
        timeout=40,
    )
    assert process.returncode == 0, process.stderr


def test_runtime_identity_changes_with_serving_code(tmp_path, monkeypatch):
    from hydroshield import camera_runtime

    package = camera_runtime.resources.files("backend.app.vision")
    for name in ("onnx_segmenter.py", "preprocess.py"):
        (tmp_path / name).write_bytes(package.joinpath(name).read_bytes())

    original = collect_runtime_identity()
    with (tmp_path / "preprocess.py").open("ab") as stream:
        stream.write(b"\n")
    monkeypatch.setattr(camera_runtime.resources, "files", lambda package: tmp_path)
    changed = collect_runtime_identity()
    assert original.serving_code_sha256 != changed.serving_code_sha256
    assert original.opencv_version == changed.opencv_version


def _hash(path: Path) -> str:
    return sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def workload(tmp_path):
    pytest.importorskip("onnx")
    pytest.importorskip("onnxruntime")
    segmenter, frame, _ = create_fixture(tmp_path)
    device = _cli("device")
    assert device.returncode == 0, device.stderr

    calibration = tmp_path / "calibration.json"
    calibration.write_text(json.dumps({
        "schema_version": 1, "status": "frozen", "mask_threshold": 0.5, "conformal_qhat": 0.15,
    }))
    scope = {"basin_id": "fixture-basin", "jurisdiction": "fixture-utility", "station_id": "fixture-station"}
    index = tmp_path / "captures.json"
    index.write_text(json.dumps({
        "schema_version": 1,
        "frames": {
            frame.name: {
                **scope, "camera_id": "fixture-camera", "record_id": "fixture-record",
                "observed_at_utc": "2026-01-01T00:00:00Z", "source_revision": "fixture-v1",
                "frame_sha256": _hash(frame), "frame_bytes": frame.stat().st_size,
            },
        },
    }))
    contract = tmp_path / "acceptance.json"
    contract.write_text(json.dumps({
        **scope, "schema_version": 2, "release_id": "fixture-measurement-only",
        "evidence_class": "target_vision_acceptance_contract",
        "model_sha256": _hash(segmenter.model_path), "calibration_sha256": _hash(calibration),
        "camera_ids": ["fixture-camera"], "edge_profile": "local-research-fixture",
        "measured_device": device.stdout.strip(), "cpu_threads": 1, "max_concurrent_inferences": 2,
        "holdout_sha256": "1" * 64, "authority_reference": "fixture-only",
        "benchmark_capture_index_sha256": _hash(index),
        "onnx_parity_sha256": "2" * 64,
        "limits": {
            "min_dry_frames": 1, "max_dry_frame_false_positive_rate": 0.1,
            "boundary_tolerance_px": 3, "min_boundary_f1": 0.8, "max_mask_disagreement": 0.001,
            "max_p95_ms": 1000.0, "max_peak_rss_bytes": 1_000_000_000,
        },
    }))
    files = {
        "calibration": calibration, "capture-index": index, "model": segmenter.model_path,
        "acceptance": contract,
    }

    def run(output, *, requests=8, acceptance_sha256=None):
        options = [value for name, path in files.items() for value in (f"--{name}", path)]
        return _cli(
            "measure", *options,
            "--acceptance-sha256", acceptance_sha256 or _hash(contract), "--data-root", tmp_path,
            "--requests", requests, "--warmups", 2, "--output", output,
        )

    return run, files, frame


def test_target_camera_cli_measures_a_bound_onnx_workload(tmp_path, workload):
    run, files, _ = workload
    original_inputs = {name: path.read_bytes() for name, path in files.items()}
    output = tmp_path / "runtime.json"
    process = run(output)
    assert process.returncode == 0, process.stderr
    original = output.read_bytes()
    evidence = TargetRuntimeEvidence.model_validate_json(original)
    assert evidence.schema_version == 2
    assert evidence.runtime_identity == collect_runtime_identity()
    assert evidence.acceptance_contract_sha256 == _hash(files["acceptance"])
    assert evidence.capture_index_sha256 == _hash(files["capture-index"])
    assert evidence.model_sha256 == _hash(files["model"])
    assert evidence.calibration_sha256 == _hash(files["calibration"])
    assert evidence.edge_profile == "local-research-fixture"
    assert evidence.measured_device == json.loads(original_inputs["acceptance"])["measured_device"]
    assert (evidence.cpu_threads, evidence.max_concurrent_inferences, evidence.inference_requests) == (1, 2, 8)
    assert evidence.p95_ms > 0
    assert evidence.peak_rss_bytes > 0

    retry = run(output)
    assert retry.returncode == 2
    assert "runtime receipt already exists" in retry.stderr
    assert output.read_bytes() == original
    assert {name: path.read_bytes() for name, path in files.items()} == original_inputs


@pytest.mark.parametrize(
    ("changed", "error"),
    [
        ("acceptance", "acceptance contract differs"),
        ("calibration", "vision calibration differs"),
        ("capture-index", "benchmark capture index differs"),
        ("model", "ONNX model changed"),
        ("frame", "benchmark capture bytes differ"),
        ("camera-scope", "unapproved camera scope"),
        ("degraded-frame", "benchmark capture is unusable"),
        ("device", "local device differs"),
        ("requests", "every configured inference slot"),
    ],
)
def test_target_camera_cli_refuses_invalid_measurement_inputs(tmp_path, workload, changed, error):
    run, files, frame = workload
    acceptance = files["acceptance"]
    accepted_sha256 = _hash(acceptance)
    requests = 8
    if changed in files:
        with files[changed].open("ab") as stream:
            stream.write(b"\n")
    elif changed == "frame":
        frame.write_bytes(b"different image")
    elif changed in {"camera-scope", "degraded-frame"}:
        index = files["capture-index"]
        captures = json.loads(index.read_bytes())
        capture = captures["frames"][frame.name]
        if changed == "camera-scope":
            capture["camera_id"] = "another-camera"
        else:
            Image.new("RGB", (128, 128)).save(frame)
            capture.update(frame_sha256=_hash(frame), frame_bytes=frame.stat().st_size)
        index.write_text(json.dumps(captures))
        payload = json.loads(acceptance.read_bytes())
        acceptance.write_text(json.dumps(payload | {"benchmark_capture_index_sha256": _hash(index)}))
        accepted_sha256 = _hash(acceptance)
    elif changed == "device":
        payload = json.loads(acceptance.read_bytes())
        acceptance.write_text(json.dumps(payload | {"measured_device": "Other device"}))
        accepted_sha256 = _hash(acceptance)
    else:
        requests = 1

    output = tmp_path / "runtime.json"
    process = run(output, requests=requests, acceptance_sha256=accepted_sha256)
    assert process.returncode == 2
    assert error in process.stderr
    assert not output.exists()
