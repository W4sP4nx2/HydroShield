from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("rasterio")
from hydroshield.evaluation import sentinel_water as study


def test_standardise_preserves_zero_support_and_channel_order():
    data = np.array([[[0, 1, 3]], [[2, 2, 2]], [[7, 3, 0]], [[4, 0, 6]]], dtype=np.float32)
    result = study._standardise(data)
    np.testing.assert_allclose(result[0, :, 0], [[0, -1, 1], [0, 0, 0], [1, -1, 0], [-1, 0, 1]])


@pytest.mark.parametrize("bad", [np.nan, -1.0, np.inf, 0.0])
def test_reject_bad_or_empty_channel(bad):
    data = np.ones((4, 3, 3), "float32")
    data[2] = bad
    with pytest.raises(ValueError):
        study._standardise(data)


def test_predict_ignores_missing_inputs_and_resolves_ties_to_land():
    import torch
    data = np.ones((4, 2, 2), "float32")
    data[0, 1, 0] = 0
    logits = torch.tensor([[[[1, 0], [0, 1]], [[1, 2], [1, 0]]]], dtype=torch.float32)
    np.testing.assert_array_equal(study._predict(lambda batch: logits, data), [[0, 1], [255, 0]])
    with pytest.raises(ValueError, match="logits"):
        study._predict(lambda batch: logits * float("nan"), data)
    with pytest.raises(ValueError, match="logits"):
        study._predict(lambda batch: logits[:, :1], data)


def test_only_measure_contrast_on_complete_neighbourhoods():
    truth = np.zeros((7, 7), "uint8")
    truth[:, 3:] = 1
    bands = np.ones((4, 7, 7), "float32")
    groups = study._groups(bands, truth)
    assert groups["low"].sum() == 10
    assert not groups["higher"].any()
    bands[:3, :, 3:] *= 2000
    truth[3, 2] = 255
    groups = study._groups(bands, truth)
    assert groups["higher"].sum() == 4
    assert not groups["low"].any()
    assert study._metrics(truth, truth, groups)["higher_hits"] == 4


def test_unverified_files_stop_before_inference(tmp_path):
    bogus = tmp_path / study.WEIGHTS
    bogus.write_bytes(b"modified")
    with pytest.raises(ValueError, match="model"):
        study._network(bogus)
    (tmp_path / "INPUTS.v1.json").write_text("{}")
    with pytest.raises(ValueError, match="INPUTS"):
        study.evaluate(tmp_path, bogus)


def test_all_metrics_keep_the_same_coverage_and_undefined_boundaries():
    truth = np.array([[0, 255], [0, 0]], dtype="uint8")
    mask = np.zeros_like(truth, dtype=bool)
    row = study._metrics(truth, truth, {"low": mask, "higher": mask})
    result = study._aggregate([{"status": "SCORED", "metrics": dict.fromkeys(study.METHODS, row)},
                               {"status": "INSUFFICIENT_ALIGNED_COVERAGE"}])
    assert result["attempted"] == 2 and result["scored"] == 1
    for metric in result["metrics"].values():
        assert metric["valid_pixels"] == 3
        assert metric["water_iou"] is None and metric["mean_boundary_f1"] is None
        assert metric["low_recall"] is None and metric["higher_recall"] is None


def test_receipt_and_policy_are_bound():
    root = Path(__file__).resolve().parents[1] / "outputs/Sentinel-test"
    if not (root / "scores.json").exists():
        pytest.skip("published scorecard is optional in minimal source distributions")
    saved = json.loads((root / "scores.json").read_bytes())
    assert saved["plan_sha256"] == hashlib.sha256((root / "plan.md").read_bytes()).hexdigest()
    assert saved["coverage_correction_sha256"] == hashlib.sha256((root / "support.md").read_bytes()).hexdigest()
    assert saved["model_sha256"] == study.MODEL_SHA and saved["inputs"] == study.SOURCES
    assert saved["pooled"] == study._aggregate(saved["chips"])
    assert saved["pooled"]["attempted"] == 12 and saved["pooled"]["scored"] == 10
    assert {m["valid_pixels"] for m in saved["pooled"]["metrics"].values()} == {918825}
    assert saved["fitting"] is False and saved["status"] == "RESEARCH_ONLY"
