import numpy as np
import pytest

from hydroshield.evaluation.metrics import segmentation_metrics
from hydroshield.evaluation.photi_boundary_metrics import PhotiBoundaryMetrics


def test_native_decoder_preserves_bilinear_argmax_and_ties():
    import torch

    from hydroshield.evaluation.photi_lakeice_ade20k import WATER_CLASSES
    from hydroshield.evaluation.photi_lakeice_boundary_reference import _native_mask

    logits = torch.rand(1, 150, 7, 13, generator=torch.Generator().manual_seed(4))
    logits[0, 21, :4, :] += 0.75
    logits[0, 0, 4:, :] = logits[0, 21, 4:, :] = 2.0
    shape = (32, 57)
    resized = torch.nn.functional.interpolate(logits, size=shape, mode="bilinear", align_corners=False)
    expected = np.isin(resized.argmax(1)[0].numpy(), tuple(WATER_CLASSES))
    assert expected.any() and not expected.all()
    np.testing.assert_array_equal(_native_mask(logits.numpy(), shape), expected)


def _water_above(row: int) -> np.ndarray:
    mask = np.zeros((20, 16), dtype=np.uint8)
    mask[:row, :] = 1
    return mask


def test_boundary_ranking_can_reverse_water_iou_ranking():
    truth = _water_above(12)
    all_water = np.ones_like(truth)
    narrow_band = np.zeros_like(truth)
    narrow_band[10:12, :] = 1

    assert segmentation_metrics(truth, all_water)["water_iou"] == pytest.approx(0.6)
    assert segmentation_metrics(truth, narrow_band)["water_iou"] == pytest.approx(1 / 6)

    metrics = PhotiBoundaryMetrics(tolerance=0)
    metrics.add(
        key=("Cam0", "Winter17-18", "frame-1"),
        truth=truth,
        predictions={"all_water": all_water, "narrow_band": narrow_band},
    )
    pooled = metrics.summary()["pooled"]
    assert pooled["reference_boundary_frames"] == 1
    all_water_summary = pooled["rules"]["all_water"]
    assert all_water_summary["mean_boundary_f1"] == 0.0
    assert all_water_summary["zero_boundary_f1_frames"] == 1
    assert all_water_summary["missing_predicted_boundary_frames"] == 1
    narrow_summary = pooled["rules"]["narrow_band"]
    assert narrow_summary["mean_boundary_f1"] == pytest.approx(2 / 3)
    assert narrow_summary["zero_boundary_f1_frames"] == 0
    assert narrow_summary["missing_predicted_boundary_frames"] == 0


def test_reference_support_is_fixed_and_no_reference_interfaces_are_reported_separately():
    truth = _water_above(10)
    dry = _water_above(0)
    wet_with_ignored_separator = truth.copy()
    wet_with_ignored_separator[10:12, :] = 255

    prediction_wet = truth.copy()
    prediction_wet[10:12, 1::2] = 1
    no_boundary = np.zeros_like(truth)
    metrics = PhotiBoundaryMetrics()
    metrics.add(
        key=("Cam0", "Winter17-18", "wet"),
        truth=truth,
        predictions={"reference": truth, "no_boundary": no_boundary},
    )
    metrics.add(
        key=("Cam0", "Winter17-18", "dry"),
        truth=dry,
        predictions={"reference": truth, "no_boundary": no_boundary},
    )
    metrics.add(
        key=("Cam1", "Winter16-17", "ignored-separator"),
        truth=wet_with_ignored_separator,
        predictions={"reference": prediction_wet, "no_boundary": no_boundary},
    )
    metrics.add(
        key=("Cam1", "Winter16-17", "fully-ignored"),
        truth=np.full_like(truth, 255),
        predictions={"reference": truth, "no_boundary": no_boundary},
    )

    summary = metrics.summary()
    pooled = summary["pooled"]
    assert pooled["frames"] == 4
    assert pooled["reference_boundary_frames"] == 1
    assert pooled["scored_no_reference_frames"] == 2
    assert pooled["wet_without_reference_frames"] == 1
    assert pooled["fully_ignored_frames"] == 1

    reference = pooled["rules"]["reference"]
    assert reference["mean_boundary_f1"] == 1.0
    assert reference["zero_boundary_f1_frames"] == 0
    assert reference["predicted_boundary_without_reference_frames"] == 1
    baseline = pooled["rules"]["no_boundary"]
    assert baseline["mean_boundary_f1"] == 0.0
    assert baseline["zero_boundary_f1_frames"] == 1
    assert baseline["missing_predicted_boundary_frames"] == 1
    assert baseline["predicted_boundary_without_reference_frames"] == 0

    camera_winters = {
        (row["camera"], row["winter"]): row for row in summary["camera_winters"]
    }
    assert set(camera_winters) == {("Cam0", "Winter17-18"), ("Cam1", "Winter16-17")}
    supported = camera_winters["Cam0", "Winter17-18"]
    assert supported["frames"] == 2
    assert supported["reference_boundary_frames"] == 1
    assert supported["scored_no_reference_frames"] == 1
    assert supported["wet_without_reference_frames"] == 0
    assert supported["rules"]["reference"]["mean_boundary_f1"] == 1.0
    assert supported["rules"]["reference"]["predicted_boundary_without_reference_frames"] == 1
    unsupported = camera_winters["Cam1", "Winter16-17"]
    assert unsupported["frames"] == 2
    assert unsupported["reference_boundary_frames"] == 0
    assert unsupported["scored_no_reference_frames"] == 1
    assert unsupported["wet_without_reference_frames"] == 1
    assert unsupported["fully_ignored_frames"] == 1
    assert unsupported["rules"]["reference"]["mean_boundary_f1"] is None
    assert unsupported["rules"]["reference"]["predicted_boundary_without_reference_frames"] == 0


def test_default_boundary_tolerance_is_three_native_pixels():
    truth = _water_above(5)
    predictions = {"three_pixels": _water_above(8), "five_pixels": _water_above(10)}
    metrics = PhotiBoundaryMetrics()
    metrics.add(key=("Cam0", "Winter17-18", "frame-1"), truth=truth, predictions=predictions)

    summary = metrics.summary()
    assert summary["boundary_tolerance_native_px"] == 3
    rules = summary["pooled"]["rules"]
    assert rules["three_pixels"]["mean_boundary_f1"] == 1.0
    assert rules["five_pixels"]["mean_boundary_f1"] == 0.0
    assert rules["five_pixels"]["zero_boundary_f1_frames"] == 1
    assert rules["five_pixels"]["missing_predicted_boundary_frames"] == 0


def test_rejected_updates_cannot_change_the_paired_denominator():
    truth = _water_above(10)
    no_boundary = np.zeros_like(truth)
    predictions = {"reference": truth, "no_boundary": no_boundary}
    first_key = ("Cam0", "Winter17-18", "frame-1")
    next_key = ("Cam1", "Winter17-18", "frame-2")
    metrics = PhotiBoundaryMetrics()
    metrics.add(key=first_key, truth=truth, predictions=predictions)
    before = metrics.summary()

    with pytest.raises(ValueError):
        metrics.add(key=first_key, truth=truth, predictions=predictions)
    assert metrics.summary() == before
    with pytest.raises(ValueError):
        metrics.add(key=next_key, truth=truth, predictions={"reference": truth})
    assert metrics.summary() == before

    metrics.add(key=next_key, truth=truth, predictions=predictions)
    pooled = metrics.summary()["pooled"]
    assert pooled["reference_boundary_frames"] == 2
    assert pooled["rules"]["reference"]["mean_boundary_f1"] == 1.0
    assert pooled["rules"]["no_boundary"]["mean_boundary_f1"] == 0.0
    assert pooled["rules"]["no_boundary"]["missing_predicted_boundary_frames"] == 2


def test_onnx_mask_disagreement_counts_only_valid_native_pixels():
    dry = _water_above(0)
    dry_with_ignore = dry.copy()
    dry_with_ignore[0, :] = 255
    changed = dry.copy()
    changed[0, 0] = 1
    changed[7, 8] = 1
    metrics = PhotiBoundaryMetrics()
    metrics.add(
        key=("Cam0", "Winter17-18", "changed"),
        truth=dry_with_ignore,
        predictions={"fp32": dry, "fp16_weights": changed},
    )
    metrics.add(
        key=("Cam0", "Winter17-18", "same"),
        truth=dry,
        predictions={"fp32": dry, "fp16_weights": dry},
    )
    metrics.add(
        key=("Cam1", "Winter16-17", "fully-ignored"),
        truth=np.full_like(dry, 255),
        predictions={"fp32": dry, "fp16_weights": np.ones_like(dry)},
    )

    summary = metrics.summary()
    assert summary["pooled"]["onnx_mask_disagreement"] == {
        "different_scored_pixels": 1,
        "scored_pixels": 624,
        "frames_with_differences": 1,
        "disagreement_fraction": pytest.approx(1 / 624),
        "max_frame_disagreement_fraction": pytest.approx(1 / 304),
    }
    ignored_group = next(row for row in summary["camera_winters"] if row["camera"] == "Cam1")
    assert ignored_group["onnx_mask_disagreement"] == {
        "different_scored_pixels": 0,
        "scored_pixels": 0,
        "frames_with_differences": 0,
        "disagreement_fraction": None,
        "max_frame_disagreement_fraction": None,
    }
