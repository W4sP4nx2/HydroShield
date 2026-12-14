"""Cross-check the saved masks against archived references without importing the model."""
import argparse
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
import rasterio
from scipy.ndimage import maximum_filter


def edge(mask, support):
    result = np.zeros_like(support)
    for axis in (0, 1):
        for delta in (-1, 1):
            neighbor = np.roll(mask, delta, axis=axis)
            result |= support & np.roll(support, delta, axis=axis) & (mask != neighbor)
    result[[0, -1], :] = False
    result[:, [0, -1]] = False
    return result


def verify(path: Path, masks: Path, samples: Path):
    report = json.loads(path.read_bytes())
    totals = {k: np.zeros(4, dtype=int) for k in report["pooled"]["metrics"]}
    count = 0
    for row in report["chips"]:
        key = row["chip"]
        if row["status"] != "SCORED":
            assert not (masks / (key + ".tif")).exists()
            continue
        with (rasterio.open(masks / (key + ".tif")) as network,
              rasterio.open(samples / "masks" / (key + ".tif")) as reference,
              rasterio.open(samples / (key + "_s2.tif")) as source):
            assert network.crs == reference.crs == source.crs
            assert network.transform == reference.transform == source.transform
            assert network.shape == reference.shape == source.shape
            prediction = network.read(1)
            assert sha256(prediction.tobytes()).hexdigest() == row["mask_sha256"]
            assert network.nodata == 255 and np.isin(prediction, [0, 1, 255]).all()
            target = reference.read(1)
            blue, green, red, nir, swir = source.read((1, 2, 3, 7, 9))
        complete = (red > 0) & (green > 0) & (blue > 0) & (nir > 0)
        assert np.array_equal(complete, prediction != 255)
        common = (target != 255) & complete
        positive = target == 1
        truth_edge = edge(positive, common)
        predictions = {"NDWI": green > nir, "MNDWI": green > swir, "OmniWaterMask_v2_network": prediction == 1}
        for name, water in predictions.items():
            metrics = row["metrics"][name]
            found = np.bincount((positive[common] * 2 + water[common]).astype(int), minlength=4)
            keys = ("true_negative", "false_positive", "false_negative", "true_positive")
            assert list(found) == [metrics[k] for k in keys]
            assert int(found.sum()) == metrics["valid_pixels"]
            water_edge = edge(water, common)
            matches = (water_edge & maximum_filter(truth_edge, 7, mode="constant")).sum()
            hits = (truth_edge & maximum_filter(water_edge, 7, mode="constant")).sum()
            p = matches / max(water_edge.sum(), 1)
            r = hits / max(truth_edge.sum(), 1)
            f1 = 2 * p * r / (p + r) if p + r else 0
            assert abs(f1 - metrics["boundary_f1"]) < 1e-10
            totals[name] += found
            count += 1
    assert count == 30
    for name, values in totals.items():
        summary = report["pooled"]["metrics"][name]
        assert values.sum() == summary["valid_pixels"] == 918825
        assert abs(values[3] / values[1:].sum() - summary["water_iou"]) < 1e-12
    print("Verified 30 confusion matrices and boundary F1 scores, 10 grids and 3 pooled water IoUs.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scores", type=Path, required=True)
    parser.add_argument("--masks", type=Path, required=True)
    parser.add_argument("--snapshot", type=Path, required=True)
    options = parser.parse_args()
    if not __debug__:
        raise RuntimeError("Run verification with assertions enabled")
    verify(options.scores, options.masks, options.snapshot)
