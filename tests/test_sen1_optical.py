"""Offline checks for the independent satellite event study."""

import json
import base64
from hashlib import md5

import numpy as np
import pytest
import rasterio
from rasterio.transform import from_origin
import torch

from hydroshield.cli.fetch_sen1 import validate
from hydroshield.cli.train_sen1 import dataset, loss_fn
from hydroshield.cli.score_sen1 import controls, verify
from hydroshield.pipelines.sen1_optical import compare, digest, read_pair


def test_sensor_mask_and_nodata(tmp_path):
    image = np.full((13, 512, 512), 1500, dtype="int16")
    image[11, 3, 6] = 0
    labels = np.zeros((1, 512, 512), dtype="int16")
    labels[0, 4, 7] = -1
    labels[0, 0, 2] = 1

    def write(name, data, x=22):
        with rasterio.open(
            tmp_path / f"k_{name}.tif",
            "w",
            driver="GTiff",
            width=512,
            height=512,
            crs=4326,
            count=len(data),
            transform=from_origin(x, 35, 0.0001, 0.0001),
            dtype="int16",
        ) as dest:
            dest.write(data)

    write("S2Hand", image)
    write("LabelHand", labels)
    rgb, y, _, _ = read_pair(tmp_path, "k")
    assert rgb[0, 4, 2] == 0.5 and y[3, 6] == y[4, 7] == 255 and y[0, 2] == 1
    labels[0, 4, 7] = 2
    write("LabelHand", labels)
    with pytest.raises(ValueError, match="label"):
        read_pair(tmp_path, "k")
    write("LabelHand", labels, x=22.0001)
    with pytest.raises(ValueError, match="grid"):
        read_pair(tmp_path, "k")


def test_leakage_blocks():
    a = dict(
        id="x", event="X", pixels="xx", day="a", bounds=[0, 0, 1, 1], split="train"
    )
    b = dict(id="y", event="Y", pixels="yy", day="b", bounds=[2, 2, 3, 3], split="test")
    thumb = np.ones((32, 32))
    assert not compare(a, b, thumb, thumb / 2)
    for field in ["id", "event", "day", "pixels", "bounds"]:
        with pytest.raises(ValueError):
            compare(a, {**b, field: a[field]}, thumb, thumb / 2)
    with pytest.raises(ValueError, match="copy"):
        compare(a, b, thumb, thumb - 0.001)
    with pytest.raises(ValueError, match="Holdout"):
        dataset(None, [b])
    with pytest.raises(ValueError, match="Holdout"):
        dataset(None, [dict(split="validation")], True)


def test_ignored_pixels_do_not_change_loss():
    y = torch.tensor([[[1, 255], [0, 255]]])
    x = torch.zeros(1, 2, 2, 2, requires_grad=True)
    loss = loss_fn(x, y)
    loss.backward()
    assert torch.isfinite(loss)
    assert x.grad[:, :, :, 1].count_nonzero() == 0
    assert x.grad[:, :, :, 0].count_nonzero() == 4


def test_spectral_controls_and_rgb():
    rgb = np.full((3, 1, 2), 0.5)
    bands = np.array([[[3, 1]], [[2, 2]], [[4, 4]], [[2, 1]], [[1, 3]]])
    pred = controls(rgb, bands, dict(weights=[1, 0, 0], intercept=-0.6))
    assert pred["NDWI"].tolist() == [[False, True]]
    assert pred["MNDWI"].tolist() == [[True, False]]
    assert not pred["rgb"].any()


def test_hash_and_run_lock(tmp_path):
    path = tmp_path / "tile"
    path.write_bytes(b"verified")
    item = dict(size=8, md5Hash=base64.b64encode(md5(b"verified").digest()))
    validate(path, item)
    path.write_bytes(b"modified")
    with pytest.raises(ValueError, match="checksum"):
        validate(path, item)
    lock = tmp_path / "lock.json"
    lock.write_text(json.dumps({"source": {}}))
    with pytest.raises(ValueError, match="Wrong run"):
        verify(tmp_path, "bad")
    with pytest.raises(ValueError, match="Source drift"):
        verify(tmp_path, digest(lock))
