from __future__ import annotations

import builtins
import io
import json
import os
from pathlib import Path
import sys

import cv2
import numpy as np
import pytest
import torch

from backend.app.vision import OnnxSegmenter
from backend.app.vision.preprocess import letterbox_mask, letterbox_transform
from hydroshield.evaluation import calibration_geometry
from hydroshield.evaluation.evaluator import EvaluationAccumulator
from hydroshield.pipelines.verify_segformer_export import verify_export
from test_segformer_candidate import _write_candidate_fixture


def test_same_logits_pass_three_pixel_tolerance_only_on_model_grid(tmp_path: Path) -> None:
    native_truth = np.zeros((32, 64), dtype=np.uint8)
    native_truth[10:, :] = 1
    transform = letterbox_transform(native_truth.shape, 32)
    assert (transform.resized_height, transform.resized_width, transform.pad_top) == (16, 32, 8)

    logits = np.empty((1, 2, 8, 8), dtype=np.float32)
    logits[0, 1, :4, :] = -4
    logits[0, 1, 4:, :] = 4
    logits[0, 0] = -logits[0, 1]
    segmenter = OnnxSegmenter(
        tmp_path / "unused.onnx", conformal_qhat=None, image_size=32,
    )
    probabilities = calibration_geometry.paired_probabilities(logits, transform, segmenter)
    truths = {
        "model_grid": letterbox_mask(native_truth, transform),
        "native_from_model_grid": native_truth,
        "native_serving": native_truth,
    }
    expected = {
        "model_grid": (1.0, 3.0, 512, 16),
        "native_from_model_grid": (0.0, 6.0, 2048, 16),
        "native_serving": (0.0, 6.0, 2048, 16),
    }
    assert probabilities.keys() == truths.keys()
    for grid, probability in probabilities.items():
        truth = truths[grid]
        assert probability.shape == truth.shape
        assert np.isfinite(probability).all()
        prediction = probability >= segmenter.mask_threshold
        f1, displacement, valid_pixels, water_start = expected[grid]
        assert np.flatnonzero(prediction[:, 0])[0] == water_start
        accumulator = EvaluationAccumulator(boundary_tolerance=3)
        record = accumulator.add("rectangular", truth, prediction, water_probability=probability)
        assert record["tolerance_pixels"] == 3
        assert record["boundary_f1"] == f1
        assert record["mean_absolute_waterline_error_px"] == displacement
        assert record["valid_pixels"] == valid_pixels
        divisor = 4 if grid == "model_grid" else 1
        assert [record[key] for key in ("true_positive", "false_negative", "false_positive", "true_negative")] == [
            1024 // divisor, 384 // divisor, 0, 640 // divisor,
        ]


def _observe_asset_reads(monkeypatch: pytest.MonkeyPatch, assets: set[Path]) -> set[Path]:
    observed: set[Path] = set()

    def observe(file):
        if isinstance(file, (str, bytes, os.PathLike)):
            path = Path(os.fsdecode(file)).resolve()
            if path in assets:
                observed.add(path)

    def wrap_open(original):
        def open_observed(file, mode="r", *args, **kwargs):
            if "r" in mode and "b" in mode:
                observe(file)
            return original(file, mode, *args, **kwargs)
        return open_observed

    imread = cv2.imread

    def imread_observed(file, *args, **kwargs):
        observe(file)
        return imread(file, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", wrap_open(builtins.open))
    monkeypatch.setattr(io, "open", wrap_open(io.open))
    monkeypatch.setattr(cv2, "imread", imread_observed)
    return observed


def _inventory(root: Path) -> dict[Path, tuple[int, int]]:
    inventory = {}
    for path in root.rglob("*"):
        if path.is_file():
            state = path.stat()
            inventory[path.relative_to(root)] = (state.st_size, state.st_mtime_ns)
    return inventory


def test_geometry_cli_reads_only_calibration_and_preserves_candidate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    before_threads = torch.get_num_threads()
    torch.set_num_threads(1)
    try:
        run, manifest, contract, config, _, _ = _write_candidate_fixture(tmp_path, export_onnx=True)
        _, passed = verify_export(run, manifest)
        assert passed
        before_run = _inventory(run)
        expected_assets = {tmp_path / "calibration.png", tmp_path / "calibration-mask.png"}
        all_assets = set(tmp_path.glob("*.png"))
        assert len(all_assets) == 6
        output = tmp_path / "calibration-geometry.json"
        arguments = [
            "calibration-geometry", "--run-dir", str(run), "--manifest", str(manifest),
            "--contract", str(contract), "--config", str(config), "--output",
        ]
        with monkeypatch.context() as watch:
            observed = _observe_asset_reads(watch, all_assets)
            watch.setattr(sys, "argv", [*arguments, str(output)])
            calibration_geometry.main()
        assert observed == expected_assets
        report = json.loads(output.read_bytes())
        assert set(report["grids"]) == {"model_grid", "native_from_model_grid", "native_serving"}
        for grid in report["grids"].values():
            assert [row["sample_id"] for row in grid["samples"]] == ["calibration"]
            assert grid["summary"]["boundary_tolerance_pixels"] == 3
            assert grid["summary"]["pooled"]["valid_pixels"] == 64 * 64

        locked_report = run / "locked_test_report.json"

        def forbidden_evaluation(*args, **kwargs):
            pytest.fail("the CLI started evaluation for a reserved output path")

        with monkeypatch.context() as forbid:
            forbid.setattr(calibration_geometry, "evaluate_calibration_geometry", forbidden_evaluation)
            forbid.setattr(sys, "argv", [*arguments, str(locked_report)])
            with pytest.raises(SystemExit) as denied:
                calibration_geometry.main()
            assert denied.value.code == 2
        assert "output must be outside the candidate run and reviewed bundle" in capsys.readouterr().err
        assert not locked_report.exists()

        mismatched_config = tmp_path / "mismatched-config.yaml"
        mismatched_config.write_bytes(config.read_bytes() + b"\n# Changed after binding\n")
        with monkeypatch.context() as watch:
            observed = _observe_asset_reads(watch, all_assets)
            with pytest.raises(ValueError, match="SHA-256 mismatch: .*mismatched-config.yaml"):
                calibration_geometry.evaluate_calibration_geometry(run, manifest, contract, mismatched_config)
            assert not observed

        mask = tmp_path / "calibration-mask.png"
        mask.write_bytes(mask.read_bytes() + b"changed after parity verification")
        with monkeypatch.context() as watch:
            observed = _observe_asset_reads(watch, all_assets)
            with pytest.raises(ValueError, match="SHA-256 mismatch: .*calibration-mask.png"):
                calibration_geometry.evaluate_calibration_geometry(run, manifest, contract, config)
            assert observed == expected_assets

        assert _inventory(run) == before_run
    finally:
        torch.set_num_threads(before_threads)
