"""The larger satellite training run: its inputs, its crops and, above all, a test flood that it never learns from."""

import json

import numpy as np
import pytest

torch = pytest.importorskip("torch")
pytest.importorskip("transformers")
from hydroshield.cli import fetch_sen1_rest, finetune_sen1 as study  # noqa: E402

SMALL, CROPS, INDICES = study.ARMS


def test_the_indices_match_their_formula_and_stay_in_range():
    bands = np.zeros((5, 2, 2), "float32")
    bands[1], bands[3], bands[4] = 300, 100, 500
    bands[:, 0, 0] = 0  # A pixel without data.
    ndwi, mndwi = study.water_indices(bands)
    assert ndwi[1, 1] == pytest.approx(.5) and mndwi[1, 1] == pytest.approx(-.25)
    assert ndwi[0, 0] == mndwi[0, 0] == 0


@pytest.mark.parametrize("arm", study.ARMS)
def test_a_crop_keeps_the_image_and_its_mask_together(arm):
    label = torch.zeros(512, 512, dtype=torch.uint8)
    label[:, 200:] = 1
    label[:40] = 255
    image = label.float().expand(5, -1, -1).half()
    for seed in range(8):
        found, mask = study.augment(image, label, arm, np.random.default_rng(seed))
        assert found.shape == (5, 256, 256) and mask.shape == (256, 256)
        assert set(mask.unique().tolist()) <= {0, 1, 255}
        assert (found[0].round() == mask).float().mean() > .97


def split(monkeypatch, tmp_path, **lists):
    base = {"train": ["Ghana_1", "USA_1", "Spain_9"], "valid": ["Ghana_2", "USA_2"], "test": ["Ghana_3", "USA_3"], "bolivia": ["Bolivia_1"]}
    for name, keys in {**base, **lists}.items():
        (tmp_path / f"flood_{name}_data.csv").write_text("\n".join(f"{key}_S1Hand.tif,{key}_LabelHand.tif" for key in keys))
    rows = [{"id": key, "split": part, "included": True} for key, part in (("India_1", "train"), ("Paraguay_1", "validation"), ("USA_1", "test"))]
    monkeypatch.setattr(study, "selected", lambda saved, name: [row for row in saved["pairs"] if row["split"] == name])
    monkeypatch.setattr(study, "pair", lambda folders, key: (None, np.full((4, 4), 255 if key == "Spain_9" else 1), None))
    (tmp_path / "manifest.json").write_text(json.dumps({"pairs": rows}))
    return study.official_split((tmp_path,), tmp_path / "manifest.json")


def test_the_test_flood_is_never_learned_from(monkeypatch, tmp_path):
    found = split(monkeypatch, tmp_path)
    assert found.train == ["Ghana_1"] and found.validation == ["Ghana_2"]  # Spain_9 has no usable pixel.
    assert found.tests == {"USA flood": ["USA_1"], "Official test": ["Ghana_3", "USA_3"], "Bolivia flood": ["Bolivia_1"]}


def test_a_test_image_in_the_training_list_stops_the_run(monkeypatch, tmp_path):
    with pytest.raises(ValueError, match="test image"):
        split(monkeypatch, tmp_path, train=["Ghana_3"])


def test_the_download_skips_what_is_already_here_and_checks_the_lists(monkeypatch, tmp_path):
    monkeypatch.setattr(fetch_sen1_rest, "validate", lambda path, pin: None)
    for name, layer in (("s2list.json", "S2Hand"), ("masklist.json", "LabelHand")):
        items = [{"name": f"v1.1/{layer}/{key}_{layer}.tif"} for key in ("USA_1", "Ghana_1")] + [{"name": f"v1.1/{layer}/"}]
        (tmp_path / name).write_text(json.dumps({"items": items}))
    assert [item["name"] for item in fetch_sen1_rest.wanted(tmp_path)] == ["v1.1/S2Hand/Ghana_1_S2Hand.tif", "v1.1/LabelHand/Ghana_1_LabelHand.tif"]


def test_a_full_disk_stops_the_download_before_it_starts(monkeypatch, tmp_path):
    monkeypatch.setattr(fetch_sen1_rest, "wanted", lambda known: [{"name": "a.tif", "size": "5"}])
    monkeypatch.setattr(fetch_sen1_rest.shutil, "disk_usage", lambda folder: type("Disk", (), {"free": 10**9})())
    with pytest.raises(SystemExit, match="disk"):
        fetch_sen1_rest.main(tmp_path / "new", tmp_path)
