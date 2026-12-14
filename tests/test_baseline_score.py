import json
from io import BytesIO
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from hydroshield.cli.score_frame import pooled_reference, select_frame
from hydroshield.evaluation.binary_score import score_counts, score_pixels
from hydroshield.evaluation.photi_lakeice_audit import PALETTE

ROOT = Path(__file__).resolve().parents[1]


def test_true_rows_predicted_columns_and_ignore():
    truth = np.array([[0, 1, 1], [0, 0, 255]])
    pred = np.array([[0, 1, 0], [1, 1, 1]])
    report = score_pixels(truth, pred)
    assert report["confusion_matrix"] == [[1, 2], [1, 1]]
    assert report["valid_pixels"] == 5
    assert report["ignored_pixels"] == 1
    assert report["pixel_accuracy"] == 2 / 5
    assert report["water_iou"] == 1 / 4
    assert report["water_dice"] == 2 / 5


@pytest.mark.parametrize(
    "truth,pred", [([[255]], [[1]]), ([[0]], [[0.1]]), ([[2]], [[1]]), ([[0, 0]], [[0]])]
)
def test_invalid_pixel_support(truth, pred):
    with pytest.raises(ValueError):
        score_pixels(np.array(truth), np.array(pred))


def test_empty_water_support_does_not_imply_water_skill():
    report = score_pixels(np.zeros((2, 2)), np.zeros((2, 2)))
    assert report["pixel_accuracy"] == 1
    assert report["water_iou"] is report["water_recall"] is None
    with pytest.raises(ValueError, match="support"):
        score_counts(dict(report, valid_pixels=5))


def test_pinned_reference_and_wrong_receipt(tmp_path):
    ref = ROOT / "tests/fixtures/public/PHOTI_LAKEICE_ADE20K_REFERENCE_2026-12-11.json"
    r = pooled_reference(ref)
    assert r["frames"] == 2096
    assert r["confusion_matrix"] == [[370058993, 88717798], [148521283, 103007239]]
    assert r["pixel_accuracy"] == pytest.approx(0.66600407366)
    bad = tmp_path / "modified.json"
    bad.write_text(json.dumps({"pooled": {}}))
    with pytest.raises(ValueError, match="pinned"):
        pooled_reference(bad)


def test_first_mixed_frame_in_order_independent_of_insertion_order():
    def mask(n):
        out = BytesIO()
        pixels = [PALETTE["liquid_water"]] * n + [PALETTE["ice"]] * (10 - n)
        Image.fromarray(np.array([pixels], dtype=np.uint8)).save(out, format="PNG")
        return out.getvalue()

    name, truth = select_frame({"c": mask(5), "a": mask(0), "b": mask(1)})
    assert name == "b" and truth.sum() == 1
